# Hisaab Flutter native client

Flutter/Dart renders native Android and iOS applications, not a WebView. The existing PWA is unchanged. This client uses the same authenticated FastAPI gateway, Firestore data, and ADK coordinator as the web client.

## Run
Install Flutter stable, Android SDK (for Android), or Xcode and CocoaPods (for iOS). Use Python 3 and Pillow. From mobile/:
```sh
python3 -m pip install Pillow
python3 tool/bootstrap.py
flutter pub get
flutter run --dart-define=HISAAB_API_URL=https://YOUR_AUTHORIZED_BACKEND
```
The bootstrap creates the platform-specific project shells, sets the Android package and iOS bundle ID to com.teamkeystone.hisaab, applies permissions and reuses the existing icon. It does not overwrite Dart source. Generated platform folders are not checked in; the CI builds regenerate them. Android requires min SDK 24 and iOS 15+. Actual dependency resolution and device support must be confirmed in CI/device tests.

## Build
```sh
flutter build apk --debug --dart-define=HISAAB_API_URL=https://YOUR_AUTHORIZED_BACKEND
flutter build appbundle --release --dart-define=HISAAB_API_URL=https://YOUR_AUTHORIZED_BACKEND
flutter build ios --simulator --dart-define=HISAAB_API_URL=https://YOUR_AUTHORIZED_BACKEND
```
Use the repository variable HISAAB_API_URL for CI. Debug APK and iOS Simulator .app are CI artifacts; without the backend URL they are configuration-only. They are not store releases. For production configure Android release keystore and Apple developer signing, provisioning and App Store Connect, then use flutter build ipa with approved signing settings. No signing keys are committed.

## Implemented
- Native Home, Speak, Stock, Credit, Activity, record-entry sheets, invoice camera/gallery, transaction approval and receipt.
- Authenticated native session credential in platform secure storage. HTTPS only; no arbitrary origin config at runtime. Browser cookie path remains same-origin. A mobile session is the same 8-hour Firebase session credential carried in Authorization, verified and tenant-scoped by the backend. Logout clears the local token; it does not revoke all devices.
- Gemini Live binary microphone PCM16/16kHz mono, server PCM16/24kHz playback, input/output transcription, observed workflow events and explicit confirmation drafts. Foreground push-to-talk; closes on background. No raw audio retained by the app. A separate recorded-audio transcription endpoint is implemented as an optional fallback but not exposed in this UI.
- Manual catalogue/customer creation, sales, restock, repayment and invoice review through real API calls. No seeded data. No model has a commit tool.
- Local UI state uses Flutter StatefulWidget and separated core services for this initial implementation. Riverpod, GoRouter, Dio, Drift and Rive are not included; they are optional future refactors. No native offline audio queue or offline financial writes yet. PWA offline capture is unchanged.

## Release gates
GitHub CI checks Dart analysis, unit tests, debug Android APK and iOS simulator compilation. Real backend URL, authorized Firebase account, actual Gemini Live calls, real iOS/Android microphone and playback, audio interruption handling, native permission and lifecycle tests, secure-storage acceptance, and App Store/Play signing remain required before production. The iOS simulator archive cannot install on a physical iPhone.

## Native flagship visual design
The app uses a custom, radial voice instrument (with state-driven listening/processing controls), bespoke navigation with a prominent Speak action, brand mark, compact conversational suggestions, a primary financial summary, stock metrics, and a coordinated white review sheet theme. Suggestions prefill text only; the owner submits requests. Visual widget tests render at 390 × 844 and check a 320px-wide viewport; their isolated fixtures do not appear in runtime data. The preview is not a physical-device screenshot.
