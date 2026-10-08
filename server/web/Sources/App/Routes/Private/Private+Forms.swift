/// Copyright ⓒ 2025 Bithead LLC. All rights reserved.

import bosslib
import Vapor

enum PrivateForm {
    struct RegisterApps: Content {
        struct ACLApp: Content {
            let bundleId: String
            let features: [String]
            /// Role label to the features it holds, as the app's routes named
            /// them. Absent for an app that names none, which receives a
            /// `default` role holding every feature.
            let roles: [String: [String]]?
        }
        
        let apps: [PrivateForm.RegisterApps.ACLApp]
    }
    
    /// An app giving its own license to a user.
    struct GrantLicense: Content {
        let bundleId: String
        let userId: Int
    }
    
    /// An app giving one of its own roles to a user, or taking it back.
    struct GrantRole: Content {
        let bundleId: String
        let userId: Int
        /// The label the app declared, which is the name BOSS stored.
        let role: String
        let revoke: Bool
    }
    
    /// An email a private service wants sent on BOSS SMTP.
    struct SendEmail: Content {
        let to: String
        let subject: String
        let body: String
    }

    struct VerifyACL: Content {
        let bundleId: String
        let feature: String?
    }

    /// Accounts a private service wants named, by id or email.
    struct LookupUsers: Content {
        var ids: [Int] = []
        var emails: [String] = []
    }
    
    struct SendNotifications: Content {
        struct Notification: Content {
            struct Controller: Content {
                // The bundle where the `NotificationController` is located
                public let bundleId: BundleID
                // Name of BOSS `NotificationController`
                public let name: String
            }
            // If `nil`, this uses the default BOSS `Notification` controller
            public let controller: SendNotifications.Notification.Controller?
            // Location where user is redirected to when the notification is tapped
            public let deepLink: String?
            // The title of the notification.
            public let title: String?
            // The message body of the notification
            public let body: String?
            // Metadata the notification may use to display dynamic data (images, names, etc.) that may not be part of the body. The source of the message will most likely either use the `body` or `metadata`. The body will most likely be created for custom events, which will prefer metadata over the body.
            public let metadata: [String: String]?
            // The user the notification is sent to
            public let userId: User.ID
            // Indicates that the notification may persist until dismissed. Persistent notifications disappear, and added to a "Notifications Panel", which a user can look back through. Non-persistent notifications are not saved and do not dismiss automatically. Therefore, the user is expected to dismiss them before they disappear in the UI.
            public let persist: Bool
        }
        
        let notifications: [PrivateForm.SendNotifications.Notification]
    }
    struct SendEvents: Content {
        let events: [bosslib.NotificationEvent]
    }

    /// Supports games which require authentication with a durable session. The caller generates the password and does not keep it after Swift stores the bcrypt hash.
    struct GameAccount: Content {
        let email: String
        let password: String
        let fullName: String
    }

    struct GameSession: Content {
        let userId: Int
    }
}
