"""Generate native platform shells with the installed Flutter SDK.
No application Dart code or dependency manifest is overwritten.
"""
from pathlib import Path
import json,plistlib,re,shutil,subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    template=Path(tmp)/'hisaab'
    subprocess.run(['flutter','create','--platforms=android,ios','--org=com.teamkeystone','--project-name=hisaab','--no-pub',str(template)],check=True)
    for name in ('android','ios'):
        target=ROOT/name
        if not target.exists():shutil.copytree(template/name,target)
manifest=ROOT/'android/app/src/main/AndroidManifest.xml'
s=manifest.read_text()
for permission in ('INTERNET','RECORD_AUDIO','CAMERA','POST_NOTIFICATIONS'):
    tag=f'<uses-permission android:name="android.permission.{permission}" />'
    if tag not in s:s=s.replace('<application',tag+'\n    <application',1)
s=re.sub(r'android:label="[^"]+"','android:label="Hisaab"',s,count=1)
if 'android:allowBackup=' not in s:s=s.replace('<application','<application android:allowBackup="false" android:usesCleartextTraffic="false"',1)
manifest.write_text(s)
gradle=ROOT/'android/app/build.gradle.kts'
if gradle.exists():
    s=gradle.read_text()
    s=re.sub(r'minSdk\s*=\s*flutter.minSdkVersion','minSdk = 24',s)
    gradle.write_text(s)
info=ROOT/'ios/Runner/Info.plist'
d=plistlib.loads(info.read_bytes());d.update({'CFBundleDisplayName':'Hisaab','NSMicrophoneUsageDescription':'Record spoken business instructions.','NSCameraUsageDescription':'Photograph invoices for review.','NSPhotoLibraryUsageDescription':'Choose invoices to review.','ITSAppUsesNonExemptEncryption':False});info.write_bytes(plistlib.dumps(d))
project=ROOT/'ios/Runner.xcodeproj/project.pbxproj'
project.write_text(re.sub(r'IPHONEOS_DEPLOYMENT_TARGET = [0-9.]+;','IPHONEOS_DEPLOYMENT_TARGET = 15.0;',project.read_text()))
# Brand icons from the existing app asset; Pillow is required for build bootstrap.
from PIL import Image
asset=ROOT.parent/'static/icon-512.png'
if not asset.exists():asset=ROOT.parent/'static/icon-192.png'
image=Image.open(asset).convert('RGB')
for folder in (ROOT/'android/app/src/main/res').glob('mipmap-*'):
    file=folder/'ic_launcher.png'
    if file.exists():
        with Image.open(file) as old:size=old.size
        image.resize(size,Image.Resampling.LANCZOS).save(file)
icons=ROOT/'ios/Runner/Assets.xcassets/AppIcon.appiconset'
for item in json.loads((icons/'Contents.json').read_text())['images']:
    if 'filename' not in item:continue
    f=icons/item['filename']
    if f.exists():
        with Image.open(f) as old:size=old.size
        image.resize(size,Image.Resampling.LANCZOS).save(f)
print('Android/iOS shells prepared. Run flutter pub get.')
