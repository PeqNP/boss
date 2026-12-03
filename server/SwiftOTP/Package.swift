// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "SwiftOTP",
    platforms: [
        .macOS(.v13)
    ],
    products: [
        .library(name: "SwiftOTP", targets: ["SwiftOTP"])
    ],
    dependencies: [
        .package(url: "https://github.com/apple/swift-crypto.git", "1.0.0"..<"4.0.0")
    ],
    targets: [
        .target(
            name: "SwiftOTP",
            dependencies: [
                .product(name: "Crypto", package: "swift-crypto")
            ],
            path: "SwiftOTP"
        )
    ]
)
