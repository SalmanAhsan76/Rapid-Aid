# Rapid Aid hosted demo

Use fictional information. This academic simulation does not dispatch real emergency services. No paid domain or local Docker installation is required for this setup. The existing Compose stack is a separate SQLite deployment.

## 1. Create a Neon project

1. Sign in at [Neon](https://console.neon.tech/) and create a project in a region close to your Render service.
2. Open **Connect**. Choose your database and role. Copy the **direct** PostgreSQL connection string with TLS enabled. Keep it private. The API maintains a small connection pool. The [Neon connection guide](https://neon.com/docs/connect/connect-from-any-app) explains the fields.
3. Start with an empty database for a new demo. To bring existing records over, complete the optional transfer below before starting Render. Nothing on your computer is uploaded automatically.

## 2. Create the API on Render

1. Sign in at [Render](https://dashboard.render.com/), connect GitHub, select **New → Blueprint**, then select the Rapid-Aid repository and main branch. The root render.yaml defines a Docker web service using backend/Dockerfile. Review the plan and region before confirming.
2. Enter DATABASE_URL using the Neon string. Set FRONTEND_ORIGIN to the intended Vercel site origin or temporarily use https://pending.invalid until step 3. The blueprint sets RAPID_AID_SECURE_COOKIES to 1. Keep a single API instance for the in-process notification listeners.
3. Deploy. Startup creates missing tables and seeds the fleet only when its table is first created. It also runs the report priority backfill. Copy the service URL, for example https://rapid-aid-api-xyz.onrender.com.
4. Visit the service URL followed by /health. Expect `{"status":"ok"}`. If startup fails, check the Render logs and the Neon connection string. A sleeping [free service](https://render.com/docs/free) may take time to wake up.

## 3. Create the website on Vercel

1. In [Vercel](https://vercel.com/new), import the GitHub repository. Set **Root Directory** to **frontend** and choose **Next.js**. Keep the default build and output settings.
2. Set RAPID_AID_API_URL to your full Render HTTPS origin, without /api or a trailing slash. Do not put the database connection string in Vercel. Use a separate API and database for previews or disable previews for untrusted branches.
3. Deploy. Copy the stable production URL. In Render → API service → Environment, replace FRONTEND_ORIGIN with this URL, including https:// and no trailing slash. Save and redeploy the API.
4. Open /api/health on the Vercel website. It should return the same JSON as the Render health check. Browser and Android clients use the website origin for sessions, including staff and facility cookies. [Next.js rewrites on Vercel](https://vercel.com/docs/rewrites) forward API traffic. Redeploy the frontend after changing RAPID_AID_API_URL.

## 4. Create accounts from Windows

Install Python 3.12 and Git. In PowerShell, open the project folder and run these commands. Use a new temporary PowerShell session for administrative work.

```powershell
Set-Location backend
py -3.12 -m venv .hosted-venv
.\.hosted-venv\Scripts\python.exe -m pip install -r requirements.txt
$secret = Read-Host 'Paste the direct Neon connection string' -AsSecureString
$env:DATABASE_URL = [System.Net.NetworkCredential]::new('', $secret).Password
```

After Render initializes the database, run the following commands once. Use different email addresses for each account. Skip accounts already imported.

```powershell
.\.hosted-venv\Scripts\python.exe -m app.create_admin
.\.hosted-venv\Scripts\python.exe -m app.create_operator
Remove-Item Env:DATABASE_URL
Remove-Variable secret
```

Sign in through /office and verify that System status shows PostgreSQL. Test public registration with a sample photo, operator access, a test facility approval, a simulated report, inbox acknowledgement and logout. Recheck the records after an API restart. Verify GPS, cookies and notifications on a real phone. Android release builds should target the Vercel URL.

## Optional transfer before step 2

Use only an authorized, current-schema SQLite snapshot. Stop local writes and make a consistent backup first. Run the first PowerShell block in step 4, then run the following command with the actual snapshot path.

```powershell
.\.hosted-venv\Scripts\python.exe -m app.import_sqlite "C:\path\to\snapshot.sqlite3"
Remove-Item Env:DATABASE_URL
Remove-Variable secret
```

The importer reads the source without modifying it. It refuses to overwrite Rapid Aid tables. It copies accounts, password hashes, photos, reports, assignments, and fleet records in one transaction. Everyone must sign in again. Keep the original backup until you have checked the hosted data. This is a one-time copy with no ongoing synchronization.

## Recovery and ongoing releases

The SQLite backup container runs only under Compose. For PostgreSQL, check the restore window available in your Neon project and test a restore to a separate branch. Arrange independent encrypted exports using [Neon's backup guidance](https://neon.com/faqs) and pg_dump with a direct connection. Protect exports like the database itself. No external backup account or schedule is created by this repository.

Review both deployment logs after pushing updates. Future changes to existing PostgreSQL columns need explicit migrations. Startup creates missing tables and will not rewrite existing PostgreSQL schemas. Rebuild the Android packages only when their website origin or native code changes.
