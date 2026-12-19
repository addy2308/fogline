#!/usr/bin/env bash
# Deploy backend + frontend. Requires: AWS CLI v2, AWS SAM CLI, python3, make.
#   ./scripts/deploy.sh                  # first time: guided
#   ALARM_EMAIL=you@example.com ./scripts/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."
STACK=${STACK:-fogline}
REGION=${AWS_REGION:-ap-south-1}

sam build
sam deploy --stack-name "$STACK" --region "$REGION" --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset \
  --parameter-overrides "AlarmEmail=${ALARM_EMAIL:-}"

out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
API=$(out ApiUrl); BUCKET=$(out SiteBucketName); DIST=$(out DistributionId); SITE=$(out SiteUrl)

TMP=$(mktemp -d); cp -r frontend/. "$TMP/"
MAPKEY=$(aws location describe-key --key-name "$(out MapKeyName)" --region "$REGION" --query Key --output text 2>/dev/null || true)
LOC=""; [ -n "$MAPKEY" ] && [ "$MAPKEY" != "None" ] && LOC=", locationApiKey: \"$MAPKEY\", region: \"$REGION\""
echo "window.FOGLINE_CONFIG = { apiBase: \"$API\"$LOC };" > "$TMP/config.js"
aws s3 sync "$TMP" "s3://$BUCKET" --delete --region "$REGION"
aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" >/dev/null
curl -s -X POST "$API/demo/seed" >/dev/null || true

echo
echo "API:  $API"
echo "Site: $SITE   (CloudFront can take a few minutes the first time)"
