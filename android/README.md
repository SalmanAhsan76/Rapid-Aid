# Android builds

The two APKs load the configured Rapid AID website. Use JDK 17, Android SDK Platform 35 and Build Tools 35.0.0. Set JAVA_HOME and ANDROID_HOME. For release builds, use a dedicated signing key outside the repository. Supply RAPID_AID_KEYSTORE (path), RAPID_AID_KEY_ALIAS and RAPID_AID_STORE_PASSWORD through the build environment. Set RAPID_AID_KEY_PASSWORD if the key password differs. Keep secrets out of source control and shell history. See [Android signing guidance](https://developer.android.com/studio/publish/app-signing).

    python3 android/build.py https://rapid.example.com

Replace the example with the deployed HTTPS origin. Verify the printed certificate fingerprint against your release certificate and test both packages on a device before distributing from android/release-apks. Rebuild whenever the origin changes and increase versionCode in AndroidManifest.template.xml for each release. Neither build mode publishes files to the website.

For development only, run `python3 android/build.py --local http://192.168.100.21:3000` with your own LAN address. This uses android/.signing/test.jks and writes to android/local-apks. Keep the release key securely backed up. Devices with test-signed apps will generally need to uninstall them before installing a release signed with a different key, which removes local app data.

Sign in to an approved facility and allow Android notifications. The shift service needs a connection to the server, and Android may stop background work. Reopen the inbox to reconnect or use Shift alerts to resume a stopped shift. Tap an assignment notification to open the inbox.
