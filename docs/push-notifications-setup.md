# Setting up phone notifications (Firebase)

The Android app can show a notification for three things: a friend request, an expense added to a
group or trip, and an expense split with you. It needs a free Firebase project and two files from it.

| File | What it is | Where it goes | Secret? |
| --- | --- | --- | --- |
| `google-services.json` | Tells the app which Firebase project to use | Into the build (see step 3) | Low, but not committed |
| Service account key (`...firebase-adminsdk....json`) | Lets the server send notifications | Render environment variable only | **Yes. Never share or commit it** |

The repository is public. Both file names are in `.gitignore`; keep it that way.

## Step 1. Add the Android app in Firebase

1. Open the [Firebase console](https://console.firebase.google.com) and open your project (or create one).
2. Click the gear icon, then **Project settings**, then the **General** tab.
3. Under **Your apps**, click **Add app** and choose the Android icon.
4. In **Android package name** enter exactly:

   ```
   com.usplit.app
   ```

5. Nickname: `USplit` (optional). Leave the SHA-1 field empty.
6. Click **Register app**, then **Download google-services.json**.
7. Skip the remaining "add the SDK" steps. The project already has them.

A package name cannot be edited afterwards. If it has a typo (for example `com.usplit.ap`), add a
second Android app with the right name and download the file again.

## Step 2. Check the file

Open the downloaded file in a text editor and find this line:

```
"package_name": "com.usplit.app"
```

If the computer named the download `google-services (1).json`, rename it to `google-services.json`.

## Step 3. Build the APK with the file

The file is read while the app is built. Adding it later has no effect until you build again.

**With the release script (home PC):** put `google-services.json` in the same folder as
`usplit-release.sh`, `release.jks` and `keystore.properties`, then run:

```bash
bash usplit-release.sh /path/to/equilibrium-finance
```

The script pushes the code (Render redeploys the server) and builds `usplit-release.apk` next to itself.

**By hand:**

```bash
cp google-services.json frontend/android/app/
cd frontend
npm ci
npm run cap:sync:android:release
cd android
./gradlew assembleRelease   # APK
./gradlew bundleRelease     # AAB, for the Play Store
```

## Step 4. Give the server its key

1. In Firebase: gear icon, **Project settings**, **Service accounts** tab.
2. Click **Generate new private key** and confirm. A `.json` file downloads.
3. In [Render](https://dashboard.render.com), open the API service (the one at
   `equilibrium-finance-tu29.onrender.com`), then **Environment**.
4. Add a variable:
   - Key: `FIREBASE_SERVICE_ACCOUNT_JSON`
   - Value: the whole contents of the downloaded file, from `{` to `}`.
5. Save. Render redeploys.
6. Delete the downloaded key, or keep it somewhere private.

If the multi-line value causes trouble, paste it as one base64 line instead. The server accepts both:

```bash
base64 < the-key-file.json | tr -d '\n'
```

The key must come from the **same Firebase project** as `google-services.json`.

In **Project settings**, **Cloud Messaging**, check that "Firebase Cloud Messaging API (V1)" says
Enabled.

The key can reach everything in its Firebase project, not just notifications. Give USplit its own
project before real users.

## Step 5. Test it

1. Make sure the latest code is pushed, so Render runs the notification code.
2. Install the new APK. It uses a new package name, so it installs beside any older copy. Open the old
   one while online first so unsent entries are saved, then uninstall it.
3. Sign in on phone A and tap **Allow** when asked about notifications.
4. Put the app in the background.
5. From a second account on another phone, send a friend request to phone A's account. The
   notification should arrive; tapping it opens Friends.
6. Once you are friends, split an expense with phone A's account, or add one to a shared group.

## If something does not work

| What you see | Likely cause and fix |
| --- | --- |
| Build fails: `No matching client found for package name 'com.usplit.app'` | The file is for a different package name. Redo step 1. |
| No permission question after signing in | The APK was built without `google-services.json` (rebuild), or Android is older than 13, which does not ask. |
| Permission was refused earlier | Phone Settings, Apps, USplit, Notifications, turn on. Then reopen the app. |
| Allowed, but nothing arrives | Check the Render logs for the two lines below, and that the latest code is deployed. |
| Log: `FIREBASE_SERVICE_ACCOUNT_JSON is not a service account key` | The value is incomplete or is the wrong file. Paste the service account key again. |
| Log: `Phone alert refused by Firebase: HTTP 401` or `403` | The key was deleted, belongs to another project, or the Messaging API is off. |
| Stopped after signing out somewhere | Signing out stops notifications on every phone of that account. Sign in again. |
