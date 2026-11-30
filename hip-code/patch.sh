#!/bin/bash
# Patch rocprofiler-compute utils.py to fix the Agent_Id string-to-int conversion
# that fails when pandas reports dtype as "string" instead of "object".
#
# Usage: sudo bash patch_rocprof_utils.sh

set -euo pipefail

UTILS_FILE="/opt/rocm/libexec/rocprofiler-compute/utils/utils.py"
BACKUP_FILE="${UTILS_FILE}.bak.$(date +%Y%m%d_%H%M%S)"

if [[ ! -f "$UTILS_FILE" ]]; then
    echo "ERROR: $UTILS_FILE not found"
    exit 1
fi

# Check if already patched
if grep -q 'result = pd.concat(' "$UTILS_FILE" 2>/dev/null; then
    echo "File already patched. Nothing to do."
    exit 0
fi

cp "$UTILS_FILE" "$BACKUP_FILE"
echo "Backup created at $BACKUP_FILE"
# Use a line-range-based patch: find the block between known anchor lines and replace it.
# This is more robust than exact string matching across heredocs.

START_MARKER='    # NB: Agent_Id is int in older rocporfv3, now switched to string with prefix'
END_MARKER='    # Ensure consistent dtype for Agent_Id and Node_Id before merging'

START_LINE=$(grep -nF "$START_MARKER" "$UTILS_FILE" | head -1 | cut -d: -f1)
END_LINE=$(grep -nF "    # Grab the Wave_Front_Size column from agent info" "$UTILS_FILE" | head -1 | cut -d: -f1)

if [[ -z "$START_LINE" || -z "$END_LINE" ]]; then
    echo "ERROR: Could not find anchor lines in $UTILS_FILE"
    exit 1
fi

# The block to replace is from START_LINE to (END_LINE - 1)
REPLACE_END=$((END_LINE - 1))

echo "Replacing lines ${START_LINE}-${REPLACE_END} ..."

# Build the new file: head up to START_LINE-1, then the replacement block, then tail from END_LINE
head -n $((START_LINE - 1)) "$UTILS_FILE" > /tmp/utils_patched.py

cat >> /tmp/utils_patched.py << 'INSERTEOF'
    # NB: Agent_Id is int in older rocporfv3, now switched to string with prefix
    # "Agent ". We need to make sure handle both cases.
    console_debug(
        f"The type of Agent ID from counter csv file is {result['Agent_Id'].dtype}"
    )

    # Convert Agent_Id from "Agent N" string format to int64 if needed.
    # Check both dtype (object) and content (string starting with "Agent ") since
    # newer pandas may report "string" dtype instead of "object".
    sample_val = str(result["Agent_Id"].iloc[0]) if len(result) > 0 else ""
    if result["Agent_Id"].dtype == "object" or sample_val.startswith("Agent "):
        try:
            # Use pd.concat to avoid DataFrame fragmentation when replacing
            # a single column (avoids the internal frame.insert path).
            agent_col = (
                result["Agent_Id"]
                .astype(str)
                .apply(lambda x: int(re.search(r"Agent (\d+)", x).group(1)))
                .astype("int64")
            )
            result = pd.concat(
                [result.drop(columns=["Agent_Id"]), agent_col.rename("Agent_Id")],
                axis=1,
            )
        except Exception as e:
            console_error(
                "v3_counter_csv_to_v2_csv",
                f'Error getting "Agent_Id": {e}',
            )

    # Ensure consistent dtype for Agent_Id and Node_Id before merging
INSERTEOF

tail -n +"${END_LINE}" "$UTILS_FILE" >> /tmp/utils_patched.py

mv /tmp/utils_patched.py "$UTILS_FILE"
echo "Successfully patched $UTILS_FILE"
echo ""
echo "To revert: sudo cp $BACKUP_FILE $UTILS_FILE"
