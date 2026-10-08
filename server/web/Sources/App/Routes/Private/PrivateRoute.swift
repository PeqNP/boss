/// Copyright ⓒ 2025 Bithead LLC. All rights reserved.

import bosslib
import Foundation
import Vapor

/// Register private routes at `/private/`.
///
/// These routes are not accessible to the public. Therefore, they do not need authorization.
public func registerPrivate(_ app: Application) {
    app.group("private") { group in
        registerSmtp(group)

        group.group("acl") { acl in
            acl.post("register") { req in
                let form = try req.content.decode(PrivateForm.RegisterApps.self)
                let apps = form.apps.map { (app: PrivateForm.RegisterApps.ACLApp) -> ACLApp in
                    .init(
                        bundleId: app.bundleId,
                        features: Set(app.features),
                        roles: (app.roles ?? [:]).mapValues(Set.init)
                    )
                }
                let paths = try await api.acl.registerApps(apps)
                boss.log.i("Registered ACL (\(paths))")
                let fragment = Fragment.RegisteredACL(paths: paths)
                return fragment
            }.openAPI(
                summary: "Register a private BOSS service's apps",
                description: "Refer to the private Python services for examples. An endpoint may indicate that a permission is required to access the respective resource. `/private/acl/register` must be called directly after all routes have been registered in the private service. Once the ACL is registered, the private service can call `/private/acl/verify` to check if the signed in user has access to the resource. An app is served by one backend — Swift or Python, not both. * Only available to private services.",
                body: .type(PrivateForm.RegisterApps.self),
                contentType: .application(.json),
                response: .type(Fragment.RegisteredACL.self),
                responseContentType: .application(.json)
            )
            
            acl.post("license") { req in
                let form = try req.content.decode(PrivateForm.GrantLicense.self)
                try await grantAppLicense(bundleId: form.bundleId, userId: form.userId)
                return Fragment.OK()
            }.openAPI(
                summary: "Grant an app license",
                description: "Give the calling app's license to a user. A license lets somebody open the app at all, and is checked before any ACL. * Only available to private services.",
                body: .type(PrivateForm.GrantLicense.self),
                contentType: .application(.json),
                response: .type(Fragment.OK.self),
                responseContentType: .application(.json)
            )
            
            acl.post("role") { req in
                let form = try req.content.decode(PrivateForm.GrantRole.self)
                try await grantAppRole(bundleId: form.bundleId, userId: form.userId,
                                       role: form.role, revoke: form.revoke)
                return Fragment.OK()
            }.openAPI(
                summary: "Grant or revoke an app role",
                description: "Give one of the calling app's roles to a user, or take it back. Takes effect at the user's next sign-in, the roles being minted into their token. * Only available to private services.",
                body: .type(PrivateForm.GrantRole.self),
                contentType: .application(.json),
                response: .type(Fragment.OK.self),
                responseContentType: .application(.json)
            )
            
            acl.get("verify") { req in
                let form = try req.content.decode(PrivateForm.VerifyACL.self)
                let user = try await verifyAccess(req, acl: .init(bundleId: form.bundleId, feature: form.feature))
                let fragment = user.user.makeUser()
                return fragment
            }.openAPI(
                summary: "Register BOSS service ACLs",
                description: "Verify a user's access to an ACL resource. * Only available to private services.",
                body: .type(PrivateForm.VerifyACL.self),
                contentType: .application(.json),
                response: .type(Fragment.User.self),
                responseContentType: .application(.json)
            )
        }

        // These routes support games which require authentication with a durable session.
        group.group("game") { game in
            game.post("account") { req async throws -> Fragment.GameAccount in
                let form = try req.content.decode(PrivateForm.GameAccount.self)
                let (user, _) = try await api.account.createUser(
                    admin: superUser(),
                    email: form.email,
                    password: form.password,
                    fullName: form.fullName,
                    verified: true
                )
                return Fragment.GameAccount(id: user.id)
            }.openAPI(
                summary: "Create a verified game account",
                description: """
                    These routes support games which require authentication \
                    with a durable session. Creates a BOSS user that is \
                    already verified and enabled, and sends no mail. * Only \
                    available to private services.
                    """,
                body: .type(PrivateForm.GameAccount.self),
                contentType: .application(.json),
                response: .type(Fragment.GameAccount.self),
                responseContentType: .application(.json)
            )

            game.post("session") { req async throws -> Fragment.GameSession in
                let form = try req.content.decode(PrivateForm.GameSession.self)
                let user = try await api.account.user(
                    auth: superUser(),
                    id: form.userId
                )
                // A year. Desktop sessions stay at 15 minutes of inactivity
                // and a 12-hour token. This one skips that cutoff.
                let session = try await api.account.makeUserSession(
                    user: user,
                    lifetime: 86_400 * 365
                )
                let expiresAt = Int(session.jwt.expiration.timeIntervalSince1970)
                return Fragment.GameSession(
                    accessToken: session.accessToken,
                    expiresAt: expiresAt
                )
            }.openAPI(
                summary: "Mint a year-long durable game session",
                description: """
                    These routes support games which require authentication \
                    with a durable session. Mints a BOSS session for a user \
                    id. The token lasts one year and skips the 15-minute \
                    inactivity cutoff. The game server calls this only after \
                    its own credential matches. * Only available to private \
                    services.
                    """,
                body: .type(PrivateForm.GameSession.self),
                contentType: .application(.json),
                response: .type(Fragment.GameSession.self),
                responseContentType: .application(.json)
            )
        }

        group.post("users") { req in
            let form = try req.content.decode(PrivateForm.LookupUsers.self)
            let users = try await api.account.lookupUsers(ids: form.ids, emails: form.emails)
            return Fragment.GetUsers(
                users: users.map { Fragment.Option(id: $0.id, name: $0.email) }
            )
        }.openAPI(
            summary: "Look up BOSS accounts by id or email",
            description: "A miss is omitted. * Only available to private services.",
            body: .type(PrivateForm.LookupUsers.self),
            contentType: .application(.json),
            response: .type(Fragment.GetUsers.self),
            responseContentType: .application(.json)
        )

        group.group("send") { notification in
            notification.post("notifications") { req in
                try await sendNotifications(request: req)
            }.openAPI(
                summary: "Send BOSS notification(s) to user(s)",
                description: "* Only available to private services.",
                body: .type(PrivateForm.SendNotifications.self),
                contentType: .application(.json),
                response: .type(Fragment.OK.self),
                responseContentType: .application(.json)
            )
            .addScope(.user)
            
            notification.post("events") { req in
                try await sendEvents(request: req)
            }.openAPI(
                summary: "Send BOSS event(s) to user(s)",
                description: "* Only available to private services.",
                body: .type(PrivateForm.SendEvents.self),
                contentType: .application(.json),
                response: .type(Fragment.OK.self),
                responseContentType: .application(.json)
            )
            .addScope(.user)
        }
    }
}

func sendNotifications(request: Request) async throws -> some Content {
    let form = try request.content.decode(PrivateForm.SendNotifications.self)
    var notifications = [bosslib.Notification]()
    for notif in form.notifications {
        let n = try await api.notification.saveNotification(
            bundleId: notif.controller?.bundleId ?? "io.bithead.boss",
            controllerName: notif.controller?.name ?? "Notification",
            deepLink: notif.deepLink,
            title: notif.title,
            body: notif.body,
            metadata: notif.metadata,
            userId: notif.userId,
            persist: notif.persist
        )
        notifications.append(n)
    }
    await ConnectionManager.shared.sendNotifications(notifications)
    return Fragment.OK()
}

func sendEvents(request: Request) async throws -> some Content {
    let form = try request.content.decode(PrivateForm.SendEvents.self)
    await ConnectionManager.shared.sendEvents(form.events)
    return Fragment.OK()
}


/// Give an app's license to a user.
private func grantAppLicense(bundleId: BundleID, userId: Int) async throws {
    let user = try await bosslib.api.account.user(auth: superUser(), id: userId)
    guard let appAclId = try await bosslib.api.acl.aclApp(bundleId: bundleId) else {
        throw bosslib.api.error.InvalidParameter(name: "bundleId")
    }
    try await bosslib.api.acl.issueAppLicense(id: appAclId, to: user)
}

/// Give one of an app's roles to a user, or take it back.
///
/// The role is found by the name the app registered, within that app — so an
/// app reaches only its own roles, whatever name it sends.
private func grantAppRole(bundleId: BundleID, userId: Int, role: String,
                          revoke: Bool) async throws {
    let user = try await bosslib.api.account.user(auth: superUser(), id: userId)
    let roles = try await bosslib.api.acl.roles(bundleId: bundleId)
    guard let found = roles.first(where: { $0.name == role }) else {
        throw bosslib.api.error.InvalidParameter(name: "role")
    }
    if revoke {
        try await bosslib.api.acl.removeRole(id: found.id, from: user)
    }
    else {
        try await bosslib.api.acl.assignRole(id: found.id, to: user)
    }
}
