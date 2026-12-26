#!/usr/bin/env bash
set -euo pipefail
p=higi-8b169
num=568171802572
pool=higi-release-pool
sa=higi-rc-release@$p.iam.gserviceaccount.com
role=HigiReleaseRemoteConfig
pin=e0935e0b11376c6cc7958c382aa689a2000b6112
trap 'echo "STOP at line $LINENO. Do not share tokens. Check the error before rerunning." >&2' ERR
[[ "$(gcloud config get-value project 2>/dev/null)" = "$p" ]] || { echo 'STOP: Select project higi-8b169.'; exit 1; }
[[ "$(gcloud projects describe "$p" --format='value(projectNumber)')" = "$num" ]] || { echo 'Project number mismatch'; exit 1; }
echo "Target: $p. Account: $(gcloud auth list --filter=status:ACTIVE --format='value(account)')"
echo "Create a dedicated service account, custom Remote Config read/update role and GitHub identity federation."
echo "Only the pinned release job on ops/remote-config is trusted. No keys or Firebase policy changes in this step."
read -rp 'Type HIGI to authorize setup: ' reply </dev/tty
[[ "$reply" = HIGI ]] || { echo 'Cancelled'; exit 0; }
gc() { gcloud --project="$p" --quiet "$@"; }
gc services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com firebaseremoteconfig.googleapis.com
# Create only. Never attach trust to an existing pool, role, or service account.
gc iam workload-identity-pools create "$pool" --location=global --display-name="Higi release only"
condition="assertion.repository_id=='1376018131' && assertion.repository_owner_id=='330939207' && assertion.ref=='refs/heads/ops/remote-config' && assertion.event_name=='push' && assertion.workflow_ref=='higicrossword/Higi-Releases/.github/workflows/require-release.yml@refs/heads/ops/remote-config' && assertion.job_workflow_sha=='$pin' && assertion.job_workflow_ref=='higicrossword/Higi-Releases/.github/workflows/rc-verified.yml@$pin'"
gc iam workload-identity-pools providers create-oidc github-higi --location=global --workload-identity-pool="$pool" --issuer-uri=https://token.actions.githubusercontent.com --attribute-mapping='google.subject=assertion.repository_id' --attribute-condition="$condition"
gc iam roles create "$role" --title='Higi release Remote Config' --permissions=cloudconfig.configs.get,cloudconfig.configs.update --stage=GA
gc iam service-accounts create higi-rc-release --display-name='Higi Remote Config publisher'
for n in {1..12}; do
  if gc iam service-accounts describe "$sa" >/dev/null 2>&1; then break; fi
  sleep 5
done
who="principal://iam.googleapis.com/projects/$num/locations/global/workloadIdentityPools/$pool/subject/1376018131"
gc iam service-accounts add-iam-policy-binding "$sa" --member="$who" --role=roles/iam.workloadIdentityUser --condition=None --format=none
gc projects add-iam-policy-binding "$p" --member="serviceAccount:$sa" --role="projects/$p/roles/$role" --condition=None --format=none
echo HIGI_SETUP_OK
