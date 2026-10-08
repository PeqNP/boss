/// Copyright ⓒ 2025 Bithead LLC. All rights reserved.

import JWTKit

public struct BOSSJWT: Equatable, Sendable {
    public var id: String
    public var issuedAt: Date
    public var subject: String
    public var expiration: Date
    public var apps: [ACLID]
    /// The roles this user holds, across every app.
    ///
    /// A role rather than the permissions it holds, so the token stays small
    /// and stable: retagging a route moves a permission between roles, and
    /// every token naming those roles reaches the new arrangement without
    /// being re-minted.
    public var roles: [ACLRoleID]
    /// Skips the 15-minute inactivity cutoff. Some apps (games) need to mint these for a year.
    /// Every other session leaves this false, and older tokens omit it.
    public var durable: Bool = false

    struct ACLAppsClaim: JWTClaim, Equatable {
        var value: [ACLID]
    }
    
    struct ACLRolesClaim: JWTClaim, Equatable {
        var value: [ACLRoleID]
    }
    
    /// This is an intermediary structure to allow `BOSSJWT` to be `Sendable`. The `JWTKit` types `IDClaim`, `IssuedAtClaim`, etc. are not `Sendable`.
    struct JWT: JWTPayload, Equatable {
        enum CodingKeys: String, CodingKey {
            /// TokenID
            case id = "id"
            case issuedAt = "iat"
            /// User.id
            case subject = "sub"
            case expiration = "exp"
            // List of app IDs the user has access to
            case apps = "apps"
            // List of roles the user holds
            case roles = "roles"
            case durable = "durable"
        }

        public var id: IDClaim
        public var issuedAt: IssuedAtClaim
        public var subject: SubjectClaim
        public var expiration: ExpirationClaim
        public var apps: ACLAppsClaim
        public var roles: ACLRolesClaim
        /// Absent on tokens minted before this claim existed.
        public var durable: Bool?
        
        public func verify(using signer: JWTKit.JWTSigner) throws {
            try expiration.verifyNotExpired()
        }
    }
    
    func make() -> JWT {
        JWT(
            id: IDClaim(value: id),
            issuedAt: IssuedAtClaim(value: issuedAt),
            subject: SubjectClaim(value: subject),
            expiration: ExpirationClaim(value: expiration),
            apps: ACLAppsClaim(value: apps),
            roles: ACLRolesClaim(value: roles),
            durable: durable
        )
    }
}
