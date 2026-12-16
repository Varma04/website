# Jenkins children request a specific operation from their own isolated CodeBuild host.
set -eu
case "$1" in build|test|prod) ;; *) exit 2;; esac
printf '%s %s\n' "$Revision" "${Digest:-none}" > "/run/jobs/$1.tmp"
mv "/run/jobs/$1.tmp" "/run/jobs/$1.request"
for attempt in {1..450}; do
  if test -f "/run/jobs/$1.done"; then
    cat "/run/jobs/$1.done"
    exit 0
  fi
  if test -f "/run/jobs/$1.failed"; then exit 1; fi
  sleep 1
done
exit 1
