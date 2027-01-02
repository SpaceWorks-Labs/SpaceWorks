#!/bin/sh
set -eu

bucket=$1
policy=$(mktemp)
trap 'rm -f "$policy"' EXIT
cat > "$policy" <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {"AWS": ["*"]},
      "Action": ["s3:GetObject"],
      "Resource": ["arn:aws:s3:::$bucket/*"]
    },
    {
      "Effect": "Deny",
      "Principal": {"AWS": ["*"]},
      "Action": ["s3:GetObject", "s3:GetObjectVersion"],
      "Resource": ["arn:aws:s3:::$bucket/staging/*"],
      "Condition": {"StringEquals": {"aws:principaltype": ["Anonymous"]}}
    }
  ]
}
EOF
mc anonymous set-json "$policy" "local/$bucket"
