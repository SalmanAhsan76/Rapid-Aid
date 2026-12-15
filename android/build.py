"""Build both independently installable packages for HTTPS or LAN servers with Android SDK 35 and JDK 17."""
import argparse
import ipaddress
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
from string import Template
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
JAVA_PACKAGE = "org.rapidaid.mobile"


def run(*args):
    subprocess.run(list(map(str, args)), check=True)


def build(kind, origin, tools, platform, jdk, keystore, signing, output):
    facility = kind == "facility"
    package = "org.rapidaid." + kind
    name = "Rapid AID Facility" if facility else "Rapid AID User"
    permissions = ""
    components = ""
    if facility:
        permissions = "\n".join(f'<uses-permission android:name="android.permission.{p}"/>'
                                for p in ["FOREGROUND_SERVICE", "FOREGROUND_SERVICE_DATA_SYNC", "POST_NOTIFICATIONS"])
        components = f'<service android:name="{JAVA_PACKAGE}.ShiftService" android:exported="false" android:foregroundServiceType="dataSync"/>'
    else:
        permissions = '<uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION"/><uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"/>'
        components = f'<provider android:name="{JAVA_PACKAGE}.CaptureProvider" android:authorities="{package}.capture" android:exported="false" android:grantUriPermissions="true"/>'

    with TemporaryDirectory() as work:
        temp = Path(work)
        manifest = temp / "AndroidManifest.xml"
        manifest.write_text(Template((HERE / "AndroidManifest.template.xml").read_text()).substitute(
            package=package, label=name, permissions=permissions, components=components))
        res = temp / "res"
        shutil.copytree(HERE / "res", res)
        (res / "xml").mkdir()
        host = urlsplit(origin).hostname
        network = '<network-security-config><base-config cleartextTrafficPermitted="false"/>'
        if origin.startswith("http://"):
            network += f'<domain-config cleartextTrafficPermitted="true"><domain>{host}</domain></domain-config>'
        (res / "xml/network.xml").write_text(network + '</network-security-config>')
        icon_color = "#155E50" if not facility else "#204C78"
        symbol = ('M16,40h32v10H16z M20,36V20l12,-8 12,8v16h-8V26h-8v10z'
                  if facility else 'M25,12h14v13h13v14H39v13H25V39H12V25h13z')
        (res / "drawable/launcher.xml").write_text(f'<vector xmlns:android="http://schemas.android.com/apk/res/android" '
            f'android:width="48dp" android:height="48dp" android:viewportWidth="64" android:viewportHeight="64">'
            f'<path android:fillColor="{icon_color}" android:pathData="M8,0h48q8,0 8,8v48q0,8 -8,8H8q-8,0 -8,-8V8q0,-8 8,-8z"/>'
            f'<path android:fillColor="#FFFFFF" android:pathData="{symbol}"/></vector>')
        gen = temp / "gen"
        gen.mkdir()
        unsigned = temp / "unsigned.apk"
        run(tools / "aapt2", "compile", "--dir", res, "-o", temp / "resources.zip")
        run(tools / "aapt2", "link", "-I", platform, "--manifest", manifest, "--java", gen,
            "-o", unsigned, temp / "resources.zip")
        config = gen / "AppConfig.java"
        config.write_text(f'package {JAVA_PACKAGE};\nfinal class AppConfig {{\n'
                          f'    static final boolean FACILITY = {str(facility).lower()};\n'
                          f'    static final String ORIGIN = {json.dumps(origin)};\n'
                          f'    static final String PATH = "{"/facilities" if facility else "/"}";\n'
                          f'    static final int NOTICE_ICON = {package}.R.drawable.alert_mark;\n}}\n')
        classes = temp / "classes"
        classes.mkdir()
        run(jdk / "javac", "-encoding", "UTF-8", "-source", "8", "-target", "8", "-bootclasspath", os.pathsep.join(map(str, [platform, tools / "core-lambda-stubs.jar"])),
            "-d", classes, *sorted((HERE / "src").rglob("*.java")), *sorted(gen.rglob("*.java")))
        code = temp / "classes.jar"
        run(jdk / "jar", "cf", code, "-C", classes, ".")
        run(tools / ("d8.bat" if os.name == "nt" else "d8"), "--min-api", "26", "--lib", platform, "--output", temp, code)
        with ZipFile(unsigned, "a") as archive:
            archive.write(temp / "classes.dex", "classes.dex")
        aligned = temp / "aligned.apk"
        run(tools / "zipalign", "-f", "4", unsigned, aligned)
        signed = temp / f"rapid-aid-{kind}.apk"
        signer = tools / ("apksigner.bat" if os.name == "nt" else "apksigner")
        run(signer, "sign", "--ks", keystore, *signing,
            "--v4-signing-enabled", "false", "--out", signed, aligned)
        run(signer, "verify", "--verbose", "--print-certs", signed)
        run(tools / "zipalign", "-c", "4", signed)
        output.mkdir(parents=True, exist_ok=True)
        shutil.copy2(signed, output / signed.name)


def normalize_origin(value):
    try:
        url = urlsplit(value)
        host = url.hostname
        port = url.port
        if (not host or port == 0 or url.username is not None or url.password is not None
                or url.path not in ("", "/") or url.query or url.fragment
                or "?" in value or "#" in value or not port and url.netloc.endswith(":")):
            raise ValueError("Invalid origin")
        if url.scheme == "https":
            host = host.encode("idna").decode("ascii").lower()
            if len(host) > 253 or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in host.split(".")
            ):
                raise ValueError("Invalid HTTPS hostname")
            if len(host.split(".")) < 2:
                raise ValueError("Use a public HTTPS hostname")
            try:
                ipaddress.ip_address(host)
            except ValueError:
                pass
            else:
                raise ValueError("Use a hostname for HTTPS")
            return f"https://{host}" + (f":{port}" if port and port != 443 else "")
        if url.scheme == "http" and port:
            address = ipaddress.IPv4Address(host)
            if not address.is_private or address.is_loopback or address.is_link_local:
                raise ValueError("Use a private LAN address")
            return f"http://{address}" + (f":{port}" if port != 80 else "")
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Supply an HTTPS hostname or private LAN HTTP IPv4 origin with port.") from exc
    raise ValueError("Supply an HTTPS hostname or private LAN HTTP IPv4 origin with port.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Use the development key, allow LAN HTTP")
    parser.add_argument("origin", help="HTTPS origin or LAN origin, e.g. https://rapid.example.com")
    args = parser.parse_args()
    try:
        origin = normalize_origin(args.origin)
    except ValueError as exc:
        parser.error(str(exc))
    keydir = HERE / ".signing"
    test_key = keydir / "test.jks"
    if args.local:
        keystore = test_key
        signing = ["--ks-key-alias", "rapid-aid-test", "--ks-pass", "pass:android"]
        output = HERE / "local-apks"
    else:
        if not origin.startswith("https://"):
            parser.error("Release builds require HTTPS. Use --local for LAN testing.")
        for name in ("RAPID_AID_KEYSTORE", "RAPID_AID_KEY_ALIAS", "RAPID_AID_STORE_PASSWORD"):
            if not os.getenv(name):
                parser.error(f"Release builds require {name}")
        keystore = Path(os.environ["RAPID_AID_KEYSTORE"]).expanduser().resolve()
        alias = os.environ["RAPID_AID_KEY_ALIAS"]
        if (not keystore.is_file() or keystore.is_relative_to(HERE.parent)
                or alias.lower() == "rapid-aid-test" or os.environ["RAPID_AID_STORE_PASSWORD"] == "android"):
            parser.error("Use a dedicated release keystore outside the project and private credentials.")
        signing = ["--ks-key-alias", alias, "--ks-pass", "env:RAPID_AID_STORE_PASSWORD"]
        if os.getenv("RAPID_AID_KEY_PASSWORD"):
            signing.extend(["--key-pass", "env:RAPID_AID_KEY_PASSWORD"])
        output = HERE / "release-apks"
    sdk = Path(os.environ["ANDROID_HOME"])
    tools = sdk / "build-tools/35.0.0"
    platform = sdk / "platforms/android-35/android.jar"
    jdk = Path(os.environ["JAVA_HOME"]) / "bin"
    if args.local and not keystore.exists():
        keydir.mkdir(mode=0o700, exist_ok=True)
        run(jdk / "keytool", "-genkeypair", "-alias", "rapid-aid-test", "-keystore", keystore,
            "-storepass", "android", "-keypass", "android", "-keyalg", "RSA", "-keysize", "3072",
            "-validity", "3650", "-dname", "CN=Rapid AID Local Test")
        keystore.chmod(0o600)
    with TemporaryDirectory() as staging:
        for kind in ["user", "facility"]:
            build(kind, origin, tools, platform, jdk, keystore, signing, Path(staging))
        output.mkdir(exist_ok=True)
        for apk in Path(staging).glob("*.apk"):
            shutil.copy2(apk, output / apk.name)
    print(f"Built both packages for {origin} in {output}")


if __name__ == "__main__":
    main()
