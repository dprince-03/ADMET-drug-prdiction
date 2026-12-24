# 08 — Mobile & Desktop Apps

---

## Flutter (feature-first, clean-ish)
```
app/
├── pubspec.yaml  pubspec.lock  analysis_options.yaml
├── lib/
│   ├── main.dart                     # bootstrap (flavors: main_dev.dart, main_prod.dart)
│   ├── app.dart                      # MaterialApp.router, theme, localization
│   ├── core/
│   │   ├── router/                   # go_router config
│   │   ├── theme/                    # tokens, ThemeData
│   │   ├── network/                  # dio client, interceptors (auth refresh)
│   │   ├── storage/                  # flutter_secure_storage, local DB (drift/isar)
│   │   └── errors/
│   ├── features/
│   │   └── invoices/
│   │       ├── data/                 # DTOs, remote/local data sources, repository impl
│   │       ├── domain/               # entities, repository interface, use cases (optional for small apps)
│   │       └── presentation/         # screens, widgets, controllers (Riverpod/Bloc)
│   ├── shared/widgets/
│   └── l10n/                         # .arb translations
├── test/  integration_test/
├── assets/
├── android/  ios/  web/  macos/  windows/  linux/
└── packages/                         # optional local packages (melos for multi-package)
```
Flutter's official architecture guide recommends **UI layer (views + view models)** and **data layer (repositories + services)**, with an optional domain layer.

## Android (Kotlin, Jetpack Compose) — multi-module
Mirrors Google's *Now in Android* reference app.
```
android/
├── settings.gradle.kts
├── gradle/libs.versions.toml         # version catalog
├── build-logic/convention/           # convention plugins: android-library, compose, hilt…
├── app/                              # Application, navigation graph, DI root
├── core/
│   ├── designsystem/                 # Compose theme + components
│   ├── data/                         # repositories
│   ├── database/                     # Room
│   ├── network/                      # Retrofit/Ktor client
│   ├── datastore/
│   ├── model/                        # plain Kotlin models
│   └── testing/
└── feature/
    ├── invoices/                     # screen + ViewModel (StateFlow) + navigation entry
    └── settings/
```
**Must-haves:** R8 for release, baseline profiles, Hilt/Koin DI, unidirectional data flow, `targetSdk` meeting Play's yearly requirement.

## iOS (Swift, SwiftUI)
```
App/
├── App.xcodeproj (or Tuist/XcodeGen project definition)
├── App/                              # @main App, AppDelegate/SceneDelegate if needed
├── Packages/                         # local Swift packages = modules
│   ├── DesignSystem/
│   ├── Networking/
│   ├── Persistence/                  # SwiftData / Core Data / GRDB
│   └── Features/
│       ├── Invoices/                 # Views, ViewModels (@Observable), Models
│       └── Settings/
├── Resources/                        # Assets.xcassets, Localizable.xcstrings, PrivacyInfo.xcprivacy
├── Tests/  UITests/
└── fastlane/ or Xcode Cloud config
```
Splitting into **local Swift packages** gives fast builds, previews and enforced boundaries. Alternatives: The Composable Architecture (TCA) for strict unidirectional state.

## React Native (Expo)
```
mobile/
├── app.config.ts  eas.json  package.json
├── app/                              # expo-router: file-based routes
│   ├── _layout.tsx
│   ├── (tabs)/_layout.tsx  index.tsx  invoices.tsx
│   └── invoice/[id].tsx
├── src/
│   ├── features/<feature>/{api,components,hooks}/
│   ├── components/ui/
│   ├── lib/{api-client,storage,notifications}/
│   └── theme/
├── assets/
└── modules/                          # local native modules (Expo Modules API), if any
```

## Kotlin Multiplatform (shared logic, native UI)
```
kmp/
├── shared/src/{commonMain,androidMain,iosMain,commonTest}/kotlin/   # domain, data, networking (Ktor), SQLDelight
├── androidApp/                       # Compose UI
├── iosApp/                           # SwiftUI, imports shared framework
└── composeApp/                       # only if using Compose Multiplatform for shared UI
```

**Mobile production must-haves:** flavors/environments, secure token storage, crash reporting with symbol upload, analytics with consent, force-update mechanism, offline handling, CI builds + signing (EAS/fastlane/Codemagic), staged rollout, privacy manifests/data-safety forms.

---

## Desktop apps

### Tauri 2 (web UI + Rust core) — small, secure
```
desktop/
├── src/                              # frontend (React/Svelte/Vue)
├── src-tauri/
│   ├── Cargo.toml  tauri.conf.json
│   ├── capabilities/                 # permission sets per window (least privilege)
│   ├── icons/
│   └── src/
│       ├── main.rs  lib.rs
│       ├── commands/                 # #[tauri::command] handlers (validate all inputs)
│       └── services/
└── package.json
```

### Electron
```
desktop/
├── src/
│   ├── main/                         # main process: windows, menus, IPC handlers, auto-update
│   ├── preload/                      # contextBridge: narrow, typed API exposed to renderer
│   └── renderer/                     # UI (React etc.) — no Node access
├── electron-builder.yml (or forge.config.ts)
└── resources/
```
Security: `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, validate IPC senders, strict CSP, code signing + notarisation, Electron Fuses.

### Qt (C++/QML)
```
app/
├── CMakeLists.txt
├── src/{core,models,services}/       # C++ logic, QObject-exposed models
├── qml/{components,views}/           # QML UI (qt_add_qml_module)
├── resources/  translations/
└── tests/
```

### .NET desktop (WPF / WinUI 3 / Avalonia / MAUI)
```
src/
├── App.Desktop/                      # Views (XAML), App.xaml, DI host
├── App.ViewModels/                   # MVVM (CommunityToolkit.Mvvm)
├── App.Core/                         # domain + services (UI-agnostic)
└── App.Infrastructure/
tests/
```

### Native Windows / macOS / Linux (GTK)
Same split: **UI layer** → **app/core library** (testable, UI-agnostic) → **platform adapters**; packaging folder per OS (MSIX/WiX, `.app` + notarisation, Flatpak/AppImage/deb).

**Desktop production must-haves:** code signing, auto-update with signed manifests, crash reporting, per-OS installers built in CI, settings in the proper OS location, accessibility, no admin rights required unless essential.
