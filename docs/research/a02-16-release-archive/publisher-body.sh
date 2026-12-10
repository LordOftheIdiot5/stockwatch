pushed=0
for attempt in 1 2 3 4 5; do
  if git push origin HEAD:main; then pushed=1; break; fi
  if [ "$attempt" -lt 5 ]; then git pull --rebase origin main; fi
done
if [ "$pushed" -ne 1 ]; then
  echo "::error::ESEF publication push failed; Pages dispatch withheld"
  exit 1
fi
# A push made with GITHUB_TOKEN does not start other workflows; deploy the site explicitly.
gh workflow run pages.yml --ref main
