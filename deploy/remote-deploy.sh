#!/bin/bash
# Asks Oracle Run Command to deploy one image on the VM, and waits for the result.
# Usage: remote-deploy.sh sha-<commit>   (needs the oci CLI signed in, and the two ids below)
# The VM's agent picks the command up by itself, so this needs no SSH and no open port.
set -euo pipefail
: "${OCI_COMPARTMENT_ID:?}" "${OCI_INSTANCE_ID:?}"
TAG="$1"

# Reads one part of the command's result. From the list, because fetching one result by its id
# needs a wider permission than the deploy user has.
execution() {
  oci instance-agent command-execution list --compartment-id "$OCI_COMPARTMENT_ID" \
    --instance-id "$OCI_INSTANCE_ID" --sort-by TIMECREATED --sort-order DESC \
    --query "data[?\"instance-agent-command-id\"=='$command_id'] | [0].$1" --raw-output
}

command_id=$(oci instance-agent command create \
  --compartment-id "$OCI_COMPARTMENT_ID" \
  --target "{\"instanceId\": \"$OCI_INSTANCE_ID\"}" \
  --content "{\"source\": {\"sourceType\": \"TEXT\", \"text\": \"sudo /opt/pennypinch/deploy.sh $TAG\"}, \"output\": {\"outputType\": \"TEXT\"}}" \
  --display-name "Deploy $TAG" \
  --timeout-in-seconds 600 \
  --query data.id --raw-output)
echo "Sent. Waiting for the VM to deploy $TAG"

# 15 minutes: the agent looks for commands every 4 or so, then the deploy has up to 10.
for _ in {1..90}; do
  sleep 10
  state=$(execution '"lifecycle-state"') || continue # a failed check: try again
  case "$state" in
    SUCCEEDED | FAILED | TIMED_OUT | CANCELED)
      execution 'content.text'
      echo "$state"
      [[ "$state" == SUCCEEDED ]]
      exit
      ;;
  esac
done
echo "No answer from the VM after 15 minutes" >&2
exit 1
