# Project HANDA — free online pilot (Render + Neon)
An independently hosted Python WSGI dashboard for authorized DepEd Region I and SDO personnel. Starts with an empty database. Local testing uses SQLite; cloud deployment requires a separate PostgreSQL connection. The dashboard does not depend on ChatGPT, Google or Microsoft sign-in.

**Pilot only. Do not enter actual school or personnel information until the hosting, data protection, access controls and backups have been approved by DepEd ICT/privacy personnel.** Use synthetic school names/IDs and private test accounts. There is no public registration.

## A. Create a free database
1. Visit https://neon.com/ and sign up for the Free plan. Create a PostgreSQL project and database dedicated to this pilot. Choose an available region close to the web service.
2. On the project dashboard, open **Connect**, select the database, and copy the PostgreSQL connection string for the database role. It usually begins with `postgresql://`. Connection pooling can be enabled. Treat the entire connection string as a password. Do not put it in GitHub or send it through chat.
3. The app initializes its own tables at launch. No manual SQL import is needed.

## B. Create a private code repository
1. Sign in to https://github.com and create a new **private** repository named e.g. `project-handa-pilot`.
2. Extract this ZIP to a new folder. Use GitHub's **Add file → Upload files** to upload the **contents** of that folder, not the ZIP file or an enclosing folder. The `render.yaml`, `app.py`, `cloud_start.py`, `storage.py`, `views.py`, `schema.json`, `style.css`, and `requirements.txt` files must be in the repository root. Commit the files.
3. Do not upload an existing `data` folder, credentials, database URL, or exported school records. This kit contains no account or assessment data.

## C. Create a free Render web service
1. Visit https://dashboard.render.com/ and sign up or log in.
2. Choose **New → Blueprint** and connect the private GitHub repository. Render reads render.yaml, which requests one free Python web service.
3. During setup enter the following environment values privately on Render:

| Variable | Value |
|---|---|
| DATABASE_URL | The actual Neon PostgreSQL connection string copied in step A |
| HANDA_ADMIN_EMAIL | Your chosen pilot administrator email |
| HANDA_ADMIN_PASSWORD | A strong unique temporary passphrase of at least 15 characters |
| HANDA_ENV | `production` (already set by render.yaml) |

The service name in render.yaml is illustrative; Render may assign a different address. The app derives its HTTPS origin from Render's built-in RENDER_EXTERNAL_URL. Do not use localhost for deployment.

4. Confirm the **Free** instance type (no paid services or disks) and deploy. If the Blueprint name is unavailable, edit the service name in render.yaml. If using the manual New → Web Service workflow instead, choose Runtime Python, Build Command `pip install -r requirements.txt`, Start Command `python cloud_start.py`, select Free, set the four variables above and the health-check path `/healthz`.
5. View the deploy log and wait until the service is live. The startup script creates the schema and the first administrator only if there is no active regional administrator. It refuses to use temporary local SQLite in cloud mode.
6. Click the real HTTPS URL shown in Render, sign in using the pilot administrator email and temporary passphrase, then choose a new password and sign in again. After confirming the new password works, remove HANDA_ADMIN_PASSWORD from Render's environment settings; it is no longer needed. Keep DATABASE_URL private and unchanged.
7. Visit **Manage Users**. Create an SDO test account, choose its division, set a unique temporary password and share it privately. The recipient must change it at first sign-in.
8. Share **only the actual Render HTTPS website URL**, not the database URL, GitHub repository or administrator credentials. Ask test users to create synthetic assessments and validate scope, edits and exports.

## Free service limitations
- Render free web services may sleep after 15 idle minutes and cold-start on the next request. The free web filesystem is temporary.
- PostgreSQL is hosted separately at Neon and is not stored on Render's temporary disk. Account records, school assessments and audit log remain in the database across Render web restarts, subject to the database provider's free-plan availability and quotas.
- Free service limits and provider terms can change. As of preparation, Neon advertises 1 GB per Free project and usage quotas; monitor its usage. No uptime guarantee or independent security audit.
- Small pilot only: the database uses an advisory transaction lock to preserve SQLite's serialized transaction semantics on PostgreSQL. Do not assume capacity for region-wide concurrent official encoding. Load-test, review storage, establish backup/recovery, and review data privacy before implementation.
- Render free services do not have shell access. Initial account setup is through environment variables at deploy time. No public bootstrap/reset route is exposed. If the sole admin loses access, an ICT administrator can use the database and a trusted server maintenance environment to run manage.py reset-password; do not reset via the public web app or share credentials.

## Local testing
Run `python start.py` in this new folder without the cloud environment variables. Create a new test administrator. Local SQLite is independent of the cloud database. Do not copy personal/official data to the pilot environment.
Run `python -m unittest discover -s tests -v` for local WSGI tests. The PostgreSQL adapter uses standard parameterized queries; end-to-end cloud testing requires an actual free PostgreSQL instance and Render deployment, not performed in this package build.

## Official provider documentation
- https://render.com/docs/free
- https://render.com/docs/infrastructure-as-code
- https://render.com/docs/configure-environment-variables
- https://neon.com/faqs
