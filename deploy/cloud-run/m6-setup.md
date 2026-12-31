# M6: set up the Google Cloud side

Do this once, before the [email pilot runbook](m6-email-pilot.md). It creates everything the release scripts expect, but no running service.

Work in [Cloud Shell](https://shell.cloud.google.com), signed in to the Google account that will own the project. It already has `gcloud` and Docker, so no key or login has to leave Google. Check the account first:

```sh
gcloud auth list
```

Keep the account address, project ID and billing ID out of Git, issues and chat logs you share.

## 1. Create the project

Use a new project, so the pilot can be removed without touching anything else. Linking billing is required even when usage stays inside the free allowance.

```sh
export PROJECT=YOUR-PROJECT-ID REGION=asia-south1
gcloud projects create "$PROJECT"
gcloud billing accounts list
gcloud billing projects link "$PROJECT" --billing-account=YOUR-BILLING-ID
gcloud config set project "$PROJECT"
gcloud services enable cloudresourcemanager.googleapis.com serviceusage.googleapis.com
```

Everything runs in Mumbai, `asia-south1`, because hosted data [must stay in India](README.md#where-data-lives). Check [Cloud Run pricing](https://cloud.google.com/run/pricing) first and record the date. The free allowance for compute and requests includes Mumbai, but the free data transfer allowance covers North America only, so expect a small charge for traffic.

## 2. Create the resources with OpenTofu

[`infra/`](infra/main.tf) is written for [OpenTofu](https://opentofu.org/docs/intro/install/), which is free and open source.

```sh
cd deploy/cloud-run/infra
cp terraform.tfvars.example terraform.tfvars   # then fill it in
tofu init
tofu plan -out pilot.tfplan
tofu apply pilot.tfplan
tofu output
```

| It creates | Why |
| --- | --- |
| Artifact Registry repository | Holds release images. Keeps the 3 newest and deletes others after 30 days. |
| Two service accounts | The web service and the one-time schema job have separate identities |
| Four empty secrets | Stored only in Mumbai. Each can be read by only one of those accounts. |
| App log bucket | Keeps app logs in Mumbai for 30 days instead of Google's global bucket. Request logs are not stored, because their URLs can contain sign-in codes. |
| Budget alert | Emails billing admins at 20%, 50% and 100% of a small monthly amount. It does not stop spending. |

`tofu output` prints `email_origin`, the address the service will have. The runbook calls it `E`. Cloud Run builds it from the service name, project number and region, so no placeholder service is needed. Confirm it after the private deploy.

OpenTofu keeps its state in this folder. Git ignores it. It holds resource names but no secret values. Keep a copy if you may delete the Cloud Shell home folder.

## 3. Create the database logins

Create the Supabase project in **South Asia (Mumbai)**. You cannot change its region later. Then connect with `psql` as `postgres` through the **session pooler** and run:

```sql
create role pursuit_provisioner login;
create role pursuit_app login;
grant create on database postgres to pursuit_provisioner;
\password pursuit_provisioner
\password pursuit_app
```

`\password` asks for each password without saving it in your history. `pursuit_provisioner` creates the tables once. `pursuit_app` can only read and write rows. Pooler usernames end with the project ref, such as `pursuit_app.PROJECTREF`.

## 4. Store the secret values

Each command waits for you to paste one value, and shows nothing as you type.

```sh
add_secret() { local value; read -rsp "$1: " value; echo; printf %s "$value" | gcloud secrets versions add "$1" --data-file=-; }
add_secret pursuit-email-db-admin   # connection string for pursuit_provisioner
add_secret pursuit-email-db         # connection string for pursuit_app
add_secret pursuit-email-supabase   # Supabase publishable key
python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode(), end="")' \
  | gcloud secrets versions add pursuit-email-cookie --data-file=-
```

Record the version numbers it prints. Releases use a name and number, such as `pursuit-email-db:1`. Give `pursuit-email-db-admin` only to `bootstrap.py` and `pursuit-email-db` only to `release.py`.

## 5. Continue with the runbook

You now have the values the [email pilot runbook](m6-email-pilot.md) needs from Google Cloud. It still needs the Supabase settings, an email sender, a Pages address and two test inboxes.

To undo this setup before the pilot starts, run `tofu destroy`. It deletes the secrets and images, so check that nothing uses them.
