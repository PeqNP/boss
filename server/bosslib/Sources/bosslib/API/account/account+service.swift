/// Copyright ⓒ 2024 Bithead LLC. All rights reserved.

import Foundation
import SwiftOTP

func validateEmail(_ email: String?) throws -> String {
    let email = try stringValue(email, field: .email)
    let parts = email.split(separator: "@")
    guard parts.count == 2 else {
        throw api.error.InvalidAccountInfo(field: .email)
    }
    return email
}

private func validateFullName(_ fullName: String?) throws -> String {
    try stringValue(fullName, field: .fullName)
}

private func validatePassword(_ password: String?) throws -> String {
    try stringValue(password, field: .password)
}

struct AccountService: AccountProvider {
    func users(session: Database.Session, user: AuthenticatedUser) async throws -> [User] {
        let conn = try await session.conn()
        if user.isSuperUser {
            return try await service.user.users(conn: conn)
        }
        let user = try await service.user.user(conn: conn, id: user.user.id)
        return [user]
    }

    func lookupUsers(
        session: Database.Session,
        ids: [User.ID],
        emails: [String]
    ) async throws -> [User] {
        let conn = try await session.conn()
        var seen = Set<User.ID>()
        var found: [User] = []
        for id in ids {
            guard let user = try? await service.user.user(conn: conn, id: id),
                  seen.insert(user.id).inserted else {
                continue
            }
            found.append(user)
        }
        for email in emails {
            let address = email.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !address.isEmpty,
                  let user = try? await service.user.user(conn: conn, email: address),
                  seen.insert(user.id).inserted else {
                continue
            }
            found.append(user)
        }
        return found
    }
    
    func createUser(session: Database.Session, email: String?) async throws -> SystemEmail {
        let email = try validateEmail(email)

        let conn = try await session.conn()

        if let user = try? await service.user.user(conn: conn, email: email) {
            /// Do not allow a user who is disabled to create an account, sign in, etc.
            guard user.enabled else {
                throw GenericError("Something went wrong. Please contact us at \(boss.config.phoneNumber).")
            }
            // Verified or not, recover user's account
            return try await createAccountRecoveryEmail(session: session, email: email)
        }
        
        let code = makeVerificationCode()
        _ = try await service.user.createAccountRecoveryCode(conn: conn, email: email, code: code)
        
        let body = """
            Thank you for signing up!
            
            Use this code to verify your Bithead account: \(code)
            
            If you did not make this request, please ignore.
            
            Regards,
            Bithead team
            \(boss.config.host)
            """
        return .init(
            email: email,
            name: nil,
            subject: "Verify your account",
            body: body,
            code: code
        )
    }
    
    func verifyUser(
        session: Database.Session,
        code: VerificationCode?,
        password: String?,
        fullName: String?
    ) async throws -> User {
        guard let code else {
            throw api.error.InvalidParameter(name: "code")
        }
        let password = try validatePassword(password)
        let fullName = try validateFullName(fullName)
        
        let conn = try await session.conn()
        try await conn.begin()
        
        // "Recover account" which is really verifying the new user's e-mail before creating their account
        let recoveryCode = try await service.user.accountRecoveryCode(conn: conn, code: code)
        try await service.user.recoverAccount(conn: conn, code: code)
        let user: User
        do {
            // An admin may have already created their account
            let tmp = try await service.user.user(conn: conn, email: recoveryCode.email)
            let updatedUser = try with(tmp) { o in
                o.password = try Bcrypt.hash(password)
                o.fullName = fullName
                o.verified = true
            }
            user = try await service.user.updateUser(conn: conn, user: updatedUser)
        }
        catch is service.error.RecordNotFound {
            user = try await createUser(
                session: session,
                email: recoveryCode.email,
                password: password,
                fullName: fullName,
                verified: true,
                enabled: true
            )
        }
        catch {
            throw error
        }
        
        // Prevent code from being used again
        _ = try await service.user.recoverAccount(conn: conn, code: code)
        
        try await conn.commit()
        return user
    }
    
    func createUser(
        session: Database.Session,
        admin: AuthenticatedUser,
        email: String?,
        password: String?,
        fullName: String?,
        verified: Bool
    ) async throws -> (User, SystemEmail?) {
        guard admin.isSuperUser else {
            throw api.error.AdminRequired()
        }

        let conn = try await session.conn()

        try await conn.begin()
        // Create verification e-mail if user is not immediately verified
        let systemEmail = verified ? nil : try await createUser(session: session, email: email)
        let user = try await createUser(
            session: session,
            email: email,
            password:  password,
            fullName: fullName,
            verified: verified,
            enabled: true
        )
        try await conn.commit()

        return (user, systemEmail)
    }
    
    func createUser(
        session: Database.Session,
        email: String?,
        password: String?,
        fullName: String?,
        verified: Bool,
        enabled: Bool
    ) async throws -> User {
        let email = try validateEmail(email)
        let password = try validatePassword(password)
        let fullName = try validateFullName(fullName)

        let conn = try await session.conn()

        if let user = try? await service.user.user(conn: conn, email: email) {
            if user.verified {
                throw GenericError("This user is already verified. If you need your username, org, password, or wish to use to use this same email address with a different organization, please call \(boss.config.phoneNumber).")
            }
            else {
                throw GenericError("This user is not verified. To verify your account, please call \(boss.config.phoneNumber).")
            }
        }

        let user = try await service.user.createUser(
            conn: conn,
            system: .boss,
            email: email,
            password: Bcrypt.hash(password),
            fullName: fullName,
            verified: verified,
            enabled: enabled
        )

        boss.log.i("Created new user ID (\(user.id)) email (\(email))")
        return user
    }

    func saveUser(
        session: Database.Session,
        user: AuthenticatedUser,
        id: User.ID?,
        email: String?,
        password: String?,
        fullName: String?,
        verified: Bool,
        enabled: Bool
    ) async throws -> User {
        let conn = try await session.conn()
        if let id {
            guard let fullName else {
                throw api.error.InvalidParameter(name: "fullName")
            }
            
            var u = try await service.user.user(conn: conn, id: id)
            if let email = stringValue(email) {
                u.email = email
            }
            if let password = stringValue(password) {
                u.password = try Bcrypt.hash(password)
            }
            u.fullName = fullName
            u.verified = verified
            u.enabled = enabled
            return try await updateUser(session: session, auth: user, user: u)
        }
        else {
            guard user.isSuperUser else {
                throw api.error.AdminRequired()
            }
            return try await createUser(
                session: session,
                email: email,
                password: password,
                fullName: fullName,
                verified: verified,
                enabled: enabled
            )
        }
    }
    
    func updateUser(session: Database.Session, auth: AuthenticatedUser, user: User) async throws -> User {
        guard user.id == auth.user.id || auth.isSuperUser else {
            throw api.error.AccessDenied()
        }
        if user.mfaEnabled {
            guard user.totpSecret != nil else {
                throw api.error.TOTPSecretRequired()
            }
        }
        
        // TODO: Not tested
        let conn = try await session.conn()
        try await conn.begin()
        let user = try await service.user.updateUser(conn: conn, user: user)
        try await conn.commit()
        return user
    }
    
    func deleteUser(session: Database.Session, auth: AuthenticatedUser, id: User.ID) async throws {
        guard auth.isSuperUser || auth.user.id == id else {
            throw api.error.AccessDenied()
        }
        
        // TODO: Not (fully) tested - Cleaning has not been tested.
        let conn = try await session.conn()
        try await conn.begin()
        try await service.user.deleteUser(conn: conn, id: id)
        // NOTE: MFA (tmp_secrets) is deleted when user is deleted via cascade
        try await api.friend.cleanFriends(conn: conn, for: id)
        try await api.acl.cleanAcl(conn: conn, for: id)
        try await conn.commit()
    }
    
    func generateTotpSecret(session: Database.Session, authUser: AuthenticatedUser, user: User) async throws -> (TOTPSecret, URL) {
        guard authUser.user.id == user.id else {
            throw api.error.TOTPError("You must be the user to generate a new TOTP secret")
        }
        
        // Generate 20 byte random secret
        var generator = SystemRandomNumberGenerator()
        let bytes = [UInt8].random(count: 20, using: &generator)
        let secretData = Data(bytes)
        let base32secret = base32Encode(secretData)
        
        // Save the TOTP secret to temporary table
        // Do NOT enable MFA. This allows the secret to be tested against before enabling. It also allows the TOTP to be regenerated, if needed.
        let conn = try await session.conn()
        try await service.user.createMfa(conn: conn, user: user, totpSecret: base32secret)
        
        guard let otpauthUrl = URL(string: "otpauth://totp/BOSS:\(user.email)?secret=\(base32secret)") else {
            throw api.error.TOTPError("Failed to generate OTP auth URL")
        }
        
        return (base32secret, otpauthUrl)
    }
    
    func registerMfa(session: Database.Session, authUser: AuthenticatedUser, code: MFACode?) async throws -> User {
        guard let code else {
            throw api.error.RequiredParameter("MFA Code")
        }
        
        let conn = try await session.conn()
        try await conn.begin()
        let mfa = try await service.user.mfa(conn: conn, user: authUser.user)
        guard let data = base32DecodeToData(mfa.secret) else {
            try await service.user.deleteMfa(conn: conn, user: authUser.user)
            throw api.error.TOTPError("Failed to decode MFA secret. Retry enabling MFA on this account.")
        }
        
        let totp = TOTP(secret: data, digits: 6, timeInterval: 30, algorithm: .sha1)
        let generatedCode = totp?.generate(time: .now)
        guard code == generatedCode else {
            throw api.error.InvalidMFA()
        }
        
        try await service.user.deleteMfa(conn: conn, user: authUser.user)
        var user = authUser.user
        user.mfaEnabled = true
        user.totpSecret = mfa.secret
        user = try await service.user.updateUser(conn: conn, user: user)
        try await conn.commit()
        
        return user
    }
    
    func user(session: Database.Session, auth: AuthenticatedUser, id: User.ID) async throws -> User {
        guard auth.user.id == id || auth.isSuperUser else {
            throw api.error.AccessDenied()
        }
        
        let conn = try await session.conn()
        let user = try await service.user.user(conn: conn, id: id)
        return user
    }
    
    func signIn(session: Database.Session, email: String?, password: String?) async throws -> (User, UserSession) {
        let user = try await verifyCredentials(session: session, email: email, password: password)
        guard !user.mfaEnabled else {
            throw api.error.MFARequired()
        }
        
        let session = try await makeUserSession(session: session, user: user, lifetime: nil)
        return (user, session)
    }
    
    func verifyCredentials(session: Database.Session, email: String?, password: String?) async throws -> User {
        let email = try validateEmail(email)
        let password = try stringValue(password, field: .password)

        let conn = try await session.conn()
        let user = try await call(
            await service.user.user(conn: conn, email: email),
            api.error.UserNotFound()
        )

        let matches = try Bcrypt.verify(password, created: user.password)
        guard matches else {
            throw api.error.UserNotFound()
        }

        guard user.enabled else {
            throw api.error.UserNotFound()
        }
        guard user.verified else {
            throw api.error.UserIsNotVerified(user)
        }

        return user
    }
    
    func verifyMfa(session: Database.Session, authUser: AuthenticatedUser, code: String?) async throws {
        guard let code else {
            throw api.error.RequiredParameter("MFA code")
        }
        
        let user = authUser.user
        guard user.mfaEnabled else {
            throw api.error.MFANotEnabled()
        }
        guard let totpSecret = user.totpSecret else {
            throw api.error.MFANotConfigured()
        }
        guard let state = await api.sessionStore.getSessionDate(for: user.id) else {
            throw api.error.UserNotFoundInSessionStore()
        }
        
        guard let data = base32DecodeToData(totpSecret) else {
            throw api.error.TOTPError("Failed to decode MFA secret. Retry enabling MFA on this account.")
        }
        
        let totp = TOTP(secret: data, digits: 6, timeInterval: 30, algorithm: .sha1)
        let generatedCode = totp?.generate(time: .now)
        guard code == generatedCode else {
            throw api.error.InvalidMFA()
        }
        
        // Update that user passed MFA challenge
        await api.sessionStore.updateSession(
            for: user.id,
            state: .init(date: state.date, passedMfaChallenge: true)
        )
    }
    
    func makeUserSession(session: Database.Session, user: User, lifetime: TimeInterval?) async throws -> UserSession {
        let conn = try await session.conn()
            
        // Try to create new session token ID 3 times
        var tokenID: TokenID = makeTokenID()
        var exists: Bool = true
        for i in 0...2 {
            if try await service.user.sessionExists(conn: conn, tokenID: tokenID) == false {
                exists = false
                break
            }
            boss.log.w("Failed to create JWT attempt (\(i)) using token ID (\(tokenID))")
            tokenID = makeTokenID()
        }
        guard !exists else {
            throw api.error.FailedToCreateJWT()
        }
        
        await api.sessionStore.updateSession(
            for: user.id,
            state: .init(date: Date.now, passedMfaChallenge: !user.mfaEnabled)
        )

        let apps: [ACLID] = try await api.acl.userApps(for: user)
        let roles: [ACLRoleID] = try await api.acl.userRoles(for: user)
        
        let tokenLifetime = lifetime ?? Global.sessionTimeoutInSeconds
        let jwt = BOSSJWT(
            id: tokenID,
            issuedAt: .now,
            subject: String(user.id),
            expiration: .now.addingTimeInterval(tokenLifetime),
            apps: apps,
            roles: roles,
            durable: tokenLifetime > Global.sessionTimeoutInSeconds
        )
        let accessToken = try api.signer.sign(jwt)

        let userSession = UserSession(tokenId: tokenID, accessToken: accessToken, jwt: jwt)
        try await call(
            await service.user.createSession(conn: conn, userSession: userSession),
            api.error.FailedToCreateJWT()
        )

        return userSession
    }
    
    private func verifyAccessToken(
        _ accessToken: AccessToken,
        refreshToken: Bool,
        verifyMfaChallenge: Bool
    ) async throws -> BOSSJWT {
        let jwt = try await call(
            api.signer.verify(accessToken),
            api.error.InvalidJWT()
        )
        guard let userId = User.ID(jwt.subject) else {
            throw api.error.InvalidJWT()
        }
        if jwt.durable {
            // The activity clock lives in memory. A restart would otherwise
            // drop a token that is still inside its expiration.
            if await api.sessionStore.getSessionDate(for: userId) == nil {
                await api.sessionStore.updateSession(
                    for: userId,
                    state: .init(date: Date.now, passedMfaChallenge: true)
                )
            }
            return jwt
        }
        guard let state = await api.sessionStore.getSessionDate(for: userId) else {
            throw api.error.UserNotFoundInSessionStore()
        }
        if verifyMfaChallenge && !state.passedMfaChallenge {
            throw api.error.MFANotVerified()
        }
        let currentDate = Date.now
        let difference = Calendar.current.dateComponents([.minute], from: state.date, to: currentDate).minute ?? 0
        if difference > Global.maxAllowableInactivityInMinutes {
            throw api.error.UserSessionExpiredDueToInactivity()
        }
        
        // Some contexts only want to verify the access token and do NOT want to refresh the token, such as heartbeats -- when checking if the server is running and the user is signed in.
        if refreshToken {
            await api.sessionStore.updateSession(
                for: userId,
                state: .init(date: Date.now, passedMfaChallenge: state.passedMfaChallenge)
            )
        }
        
        return jwt
    }
    
    func verifyAccessToken(
        session: Database.Session,
        _ accessToken: AccessToken?,
        refreshToken: Bool,
        verifyMfaChallenge: Bool
    ) async throws -> UserSession {
        guard let accessToken else {
            throw api.error.InvalidJWT()
        }
        
        // https://jwt.io/ - Verify JWTs
        let jwt = try await verifyAccessToken(accessToken, refreshToken: refreshToken, verifyMfaChallenge: verifyMfaChallenge)

        let conn = try await session.conn()
        try await call(
            await service.user.session(conn: conn, tokenID: jwt.id),
            api.error.InvalidJWT()
        )

        return .init(tokenId: jwt.id, accessToken: accessToken, jwt: jwt)
    }
    
    func registerSlackCode(session: Database.Session, _ code: String?) async throws -> String {
//        guard let code else {
//            throw api.error.InvalidSlackCode()
//        }

        // TODO: Stage Slack registration code so that it can be associated to the respective BOSS account.
        return "fake-code"
    }
    
    func signOut(session: Database.Session, user: AuthenticatedUser) async throws {
        do {
            let conn = try await session.conn()
            try await service.user.deleteSession(conn: conn, tokenID: user.session.tokenId)
        }
        catch {
            boss.log.w("Attempting to sign out of a session that does not exist")
        }
        
        await api.sessionStore.deleteSession(for: user.user.id)
    }
    
    func createAccountRecoveryEmail(session: Database.Session, email: String?) async throws -> SystemEmail {
        guard let email else {
            throw api.error.InvalidParameter(name: "email")
        }
        
        let conn = try await session.conn()
        // User must exist with email
        let user = try await service.user.user(conn: conn, email: email)
        let existingRecoveryCode = try? await service.user.accountRecoveryCode(conn: conn, email: email)
        if let existingRecoveryCode {
            boss.log.i("Recovery already in progress w/ code (\(existingRecoveryCode.code))")
            throw api.error.AccountRecoveryInProgress()
        }
        
        let code = makeVerificationCode()
        _ = try await service.user.createAccountRecoveryCode(conn: conn, email: email, code: code)
        
        let body = """
            Hello, \(user.fullName).
            
            Your account recovery code: \(code)
            
            If you did not request a password reset code, please ignore.
            
            Regards,
            Bithead team
            \(boss.config.host)
            """
        return .init(
            email: email,
            name: user.fullName,
            subject: "Account recovery code",
            body: body,
            code: code
        )
    }
    
    func recoverAccount(session: Database.Session, code: String?, password: String?) async throws -> User {
        guard let code else {
            throw api.error.InvalidParameter(name: "code")
        }
        let password = try Bcrypt.hash(validatePassword(password))

        let conn = try await session.conn()
        try await conn.begin()
        let recoveryCode = try await service.user.accountRecoveryCode(conn: conn, code: code)
        
        _ = try await service.user.recoverAccount(conn: conn, code: code)
        
        let user = try await service.user.user(conn: conn, email: recoveryCode.email)
        let updatedUser = with(user) { o in
            o.password = password
        }
        _ = try await service.user.updateUser(conn: conn, user: updatedUser)
        
        try await conn.commit()
        
        return updatedUser
    }
}
