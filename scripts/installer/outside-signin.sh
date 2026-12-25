#!/usr/bin/env bash
# "Outside services" Sign-in row (decision 949): Supabase Auth or Firebase Auth as an extra member
# sign-in provider. SpaceWorks keeps its own accounts, roles and two-step sign-in; the hosted
# service only proves who the person is. Every answer is a PUBLIC identifier, never a secret, so
# asking here keeps "provider keys are collected later in the console" true. Questions only;
# write_signin_environment records them in .env and configure_setup_identity_provider seeds a
# DISABLED provider row (manage.py add_identity_provider) that the superadmin enables after a test.
#
# Answer keys: SIGNIN_CHOICE (1 SpaceWorks accounts only, 2 Supabase Auth, 3 Firebase Auth)
#   SUPABASE_URL | FIREBASE_PROJECT_ID FIREBASE_WEB_API_KEY FIREBASE_AUTH_DOMAIN

signin_defaults() {
  SIGNIN_CHOICE=${SIGNIN_CHOICE:-1}; SUPABASE_URL=${SUPABASE_URL:-}; FIREBASE_PROJECT_ID=${FIREBASE_PROJECT_ID:-}
  FIREBASE_WEB_API_KEY=${FIREBASE_WEB_API_KEY:-}; FIREBASE_AUTH_DOMAIN=${FIREBASE_AUTH_DOMAIN:-}
}

# The IDENTITY_PROVIDER word for an answer number ("" = SpaceWorks accounts only).
signin_provider_word() {
  case "$1" in 2) echo supabase ;; 3) echo firebase ;; *) echo '' ;; esac
}

# Prints why a value cannot be used and returns 1, or returns 0. $1 kind, $2 value.
signin_value_problem() {
  case "$1" in
    supabase_url) [[ "$2" =~ ^https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:[0-9]{1,5})?/?$ ]] \
      || { echo 'Use the project URL from Supabase settings, for example https://abcd.supabase.co.'; return 1; } ;;
    firebase_project) [[ "$2" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]] \
      || { echo 'Use the Firebase project ID: 6-30 lowercase letters, digits and hyphens.'; return 1; } ;;
    firebase_key) [[ "$2" =~ ^[A-Za-z0-9_-]{20,128}$ ]] \
      || { echo 'Use the web API key from the Firebase project settings (it is public, not a secret).'; return 1; } ;;
    firebase_domain) [[ "$2" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] \
      || { echo 'Use the auth domain, for example my-project.firebaseapp.com.'; return 1; } ;;
  esac
}

# question, then the stricter check; a bad noninteractive answer is refused rather than re-asked.
signin_question() {
  local key="$1" label="$2" kind="$3" problem
  while true; do
    question "$key" "$label" '' text || return 1
    # Hosts and project IDs are case-insensitive; an API key is not.
    [[ "$kind" == firebase_key ]] || printf -v "$key" '%s' "$(printf '%s' "${!key}" | tr '[:upper:]' '[:lower:]')"
    problem="$(signin_value_problem "$kind" "${!key}")" && return 0
    echo "$problem"
    [[ "${SETUP_NON_INTERACTIVE:-0}" != 1 ]] || { echo "Invalid noninteractive answer: $key" >&2; return 64; }
  done
}

ask_outside_signin() {
  echo 'Sign-in:'
  echo '  1) SpaceWorks accounts only (recommended): password, phone, passkeys and the providers you pick in the console.'
  echo '  2) Also Supabase Auth - members sign in with the accounts they already have in your Supabase project.'
  echo '  3) Also Firebase Auth - members sign in with the accounts they already have in your Firebase project.'
  question SIGNIN_CHOICE 'Sign-in' 1 choices:1,2,3 || return 1
  case "$SIGNIN_CHOICE" in
    2) signin_question SUPABASE_URL 'Supabase project URL (https://<ref>.supabase.co)' supabase_url || return 1
       echo "Add $(signin_callback_hint) to Supabase Auth > URL Configuration > Redirect URLs." ;;
    3) signin_question FIREBASE_PROJECT_ID 'Firebase project ID' firebase_project || return 1
       signin_question FIREBASE_WEB_API_KEY 'Firebase web API key' firebase_key || return 1
       signin_question FIREBASE_AUTH_DOMAIN 'Firebase auth domain (my-project.firebaseapp.com)' firebase_domain || return 1 ;;
  esac
  [[ "$SIGNIN_CHOICE" == 1 ]] || echo 'The provider is added switched off; switch it on in the staff console (Platform settings, Single sign-on) after a test sign-in.'
}

signin_callback_hint() { printf 'https://%s/auth/supabase/callback' "${WEBHOST:-your-site}"; }

signin_summary() {
  signin_defaults
  case "$SIGNIN_CHOICE" in
    2) echo "Supabase Auth ($SUPABASE_URL)" ;; 3) echo "Firebase Auth ($FIREBASE_PROJECT_ID)" ;;
    *) echo 'SpaceWorks accounts only' ;;
  esac
}

# Called inside write_outside_environment. Writes nothing for "SpaceWorks accounts only".
write_signin_environment() {
  signin_defaults
  local word; word="$(signin_provider_word "$SIGNIN_CHOICE")"
  [[ -n "$word" ]] || return 0
  env_setting IDENTITY_PROVIDER "$word"
  if [[ "$word" == supabase ]]; then
    env_setting SUPABASE_URL "${SUPABASE_URL%/}"
  else
    env_setting FIREBASE_PROJECT_ID "$FIREBASE_PROJECT_ID"
    env_setting FIREBASE_WEB_API_KEY "$FIREBASE_WEB_API_KEY"
    env_setting FIREBASE_AUTH_DOMAIN "$FIREBASE_AUTH_DOMAIN"
  fi
}
