# %% [markdown]
# # XtraVal — Facility Crosswalk Builder
#
# **File:** `notebooks/01_facility_crosswalk.ipynb`
#
# This notebook merges your ePHC facility list with your DHIS2 facility list
# to create a single crosswalk CSV that maps each PHC across both systems.
#
# **Inputs:**
# - `data/reference/ephc_facilities.csv` (from psql export)
# - `data/reference/dhis2_facilities.csv` (from download_dhis2_phcs.py)
#
# **Output:**
# - `data/reference/facility_crosswalk.csv`
#
# **After this notebook:** Run `python scripts/load_crosswalk.py` to push
# the CSV into the Django FacilityCrosswalk database table.
#
# **How to use this file:**
# Option A: Open in Jupyter — `jupyter notebook` from your venv terminal
# Option B: Open in VS Code — install the "Jupyter" extension, then open this .py file
#           VS Code recognizes `# %%` markers as notebook cells

# %% [markdown]
# ## Step 1: Load both CSV files

# %%
import pandas as pd
import os
from pathlib import Path

# Navigate to project root (works whether you run from notebooks/ or project root)
# If running from notebooks/, go up one level
PROJECT_ROOT = Path(os.getcwd())
if PROJECT_ROOT.name == "notebooks":
    PROJECT_ROOT = PROJECT_ROOT.parent

print(f"Project root: {PROJECT_ROOT}")

# Load ePHC facilities
ephc_path = PROJECT_ROOT / "data" / "reference" / "ephc_facilities.csv"
ephc_df = pd.read_csv(ephc_path)
print(f"\nePHC facilities loaded: {len(ephc_df)} rows")
print(f"Columns: {list(ephc_df.columns)}")
ephc_df.head()

# %%
# Load DHIS2 facilities
dhis2_path = PROJECT_ROOT / "data" / "reference" / "dhis2_facilities.csv"
dhis2_df = pd.read_csv(dhis2_path)
print(f"DHIS2 facilities loaded: {len(dhis2_df)} rows")
print(f"Columns: {list(dhis2_df.columns)}")
dhis2_df.head()

# %% [markdown]
# ## Step 2: Explore both datasets
#
# Before matching, understand what you're working with.

# %%
# ePHC: count per LGA
print("═" * 50)
print("ePHC facilities per LGA:")
print("═" * 50)
print(ephc_df.groupby("lga").size().sort_index().to_string())
print(f"\nTotal: {len(ephc_df)}")

# %%
# DHIS2: count per parent (LGA or Ward)
print("═" * 50)
print("DHIS2 facilities per parent org unit:")
print("═" * 50)
print(dhis2_df.groupby("parent_name").size().sort_index().to_string())
print(f"\nTotal: {len(dhis2_df)}")

# %% [markdown]
# ## Step 3: Normalize facility names for matching
#
# ePHC and DHIS2 may spell facility names differently:
# - "Abakpa Nike PHC" vs "Abakpa Nike Primary Health Centre"
# - "Uwani HC" vs "Uwani Health Centre"
#
# We normalize by: lowercasing, removing common suffixes, stripping whitespace.


# %%
def normalize_name(name):
    """
    Normalize a facility name for fuzzy matching.

    Steps:
    1. Convert to lowercase
    2. Strip leading/trailing whitespace
    3. Remove common suffixes that differ between systems
    4. Remove extra spaces

    Example:
        "Abakpa Nike Primary Health Centre" → "abakpa nike"
        "Abakpa Nike PHC"                   → "abakpa nike"
    """
    if pd.isna(name):
        return ""

    name = str(name).lower().strip()

    # Remove common suffixes (order matters — remove longer ones first)
    suffixes_to_remove = [
        "primary health care centre",
        "primary health care center",
        "primary health centre",
        "primary health center",
        "health centre",
        "health center",
        "health post",
        "health facility",
        "model primary health care",
        "model phc",
        "phc",
        "hc",
        "hp",
    ]

    for suffix in suffixes_to_remove:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
            break  # Only remove one suffix

    # Remove extra spaces
    name = " ".join(name.split())

    return name


# Apply normalization to both DataFrames
ephc_df["normalized_name"] = ephc_df["name"].apply(normalize_name)
dhis2_df["normalized_name"] = dhis2_df["dhis2_name"].apply(normalize_name)

# Preview the normalization
print("ePHC name normalization examples:")
for _, row in ephc_df.head(10).iterrows():
    print(f"  '{row['name']}' → '{row['normalized_name']}'")

print(f"\nDHIS2 name normalization examples:")
for _, row in dhis2_df.head(10).iterrows():
    print(f"  '{row['dhis2_name']}' → '{row['normalized_name']}'")

# %% [markdown]
# ## Step 4: Normalize LGA names
#
# The LGA column may also differ between systems. We need to map them
# so we can match facilities WITHIN the same LGA.

# %%
# See all unique LGA names from both systems side by side
ephc_lgas = sorted(ephc_df["lga"].unique())
dhis2_lgas = sorted(dhis2_df["parent_name"].unique())

print("ePHC LGAs:")
for lga in ephc_lgas:
    print(f"  {lga}")

print(f"\nDHIS2 parent org units:")
for lga in dhis2_lgas:
    print(f"  {lga}")

# %% [markdown]
# ### Create LGA mapping
#
# If the LGA names differ between systems, create a mapping here.
# Look at the two lists above and match them.
#
# **EDIT THIS DICTIONARY** to match your actual LGA names:

# %%
# ═══════════════════════════════════════════════════════════════
# EDIT THIS: Map DHIS2 parent names to ePHC LGA names
# ═══════════════════════════════════════════════════════════════
# If names are identical in both systems, this mapping is just
# {"Enugu East": "Enugu East", "Enugu South": "Enugu South", ...}
#
# If they differ, map DHIS2 name → ePHC name. For example:
# {"Enugu East LGA": "Enugu East", "Enugu Sth": "Enugu South"}
#
# Look at the output of the cell above and create the correct mapping.

lga_mapping = {
    # DHIS2 parent_name : ePHC lga name
    # REPLACE THESE WITH YOUR ACTUAL VALUES
    # Example entries — edit to match your data:
    # "Aninri": "Aninri",
    # "Awgu": "Awgu",
    # "Enugu East": "Enugu East",
    # ... add all LGAs ...
}

# If LGA names are IDENTICAL in both systems (common case),
# auto-generate the mapping:
if not lga_mapping:
    print("LGA mapping is empty — auto-generating identity mapping.")
    print("If LGA names differ between systems, edit the lga_mapping dict above.\n")

    # Try exact matches first
    for dhis2_lga in dhis2_lgas:
        for ephc_lga in ephc_lgas:
            if dhis2_lga.lower().strip() == ephc_lga.lower().strip():
                lga_mapping[dhis2_lga] = ephc_lga
                break

    # Show what matched and what didn't
    matched = set(lga_mapping.keys())
    unmatched_dhis2 = set(dhis2_lgas) - matched
    unmatched_ephc = set(ephc_lgas) - set(lga_mapping.values())

    print(f"Auto-matched LGAs: {len(matched)}")
    if unmatched_dhis2:
        print(f"DHIS2 LGAs NOT matched: {unmatched_dhis2}")
    if unmatched_ephc:
        print(f"ePHC LGAs NOT matched: {unmatched_ephc}")

# Apply the mapping to DHIS2 DataFrame
dhis2_df["lga_mapped"] = dhis2_df["parent_name"].map(lga_mapping)
unmapped = dhis2_df[dhis2_df["lga_mapped"].isna()]
if len(unmapped) > 0:
    print(f"\nWARNING: {len(unmapped)} DHIS2 facilities have unmapped LGAs:")
    print(unmapped["parent_name"].value_counts().to_string())

print(f"\nLGA mapping complete.")
print(lga_mapping)

# %% [markdown]
# ## Step 5: Exact matching within LGA
#
# First pass: find facilities where the normalized name matches exactly
# between ePHC and DHIS2, within the same LGA.

# %%
# Prepare for matching
matches = []  # Will hold all matched pairs
ephc_matched_ids = set()  # Track which ePHC IDs have been matched
dhis2_matched_uids = set()  # Track which DHIS2 UIDs have been matched

# Exact match within each LGA
for ephc_lga in ephc_df["lga"].unique():
    # Get ePHC facilities in this LGA
    ephc_in_lga = ephc_df[ephc_df["lga"] == ephc_lga]

    # Get DHIS2 facilities mapped to this LGA
    dhis2_in_lga = dhis2_df[dhis2_df["lga_mapped"] == ephc_lga]

    for _, ephc_row in ephc_in_lga.iterrows():
        for _, dhis2_row in dhis2_in_lga.iterrows():
            if ephc_row["normalized_name"] == dhis2_row["normalized_name"]:
                # Exact match found!
                if (
                    ephc_row["id"] not in ephc_matched_ids
                    and dhis2_row["dhis2_uid"] not in dhis2_matched_uids
                ):
                    matches.append(
                        {
                            "ephc_id": ephc_row["id"],
                            "ephc_name": ephc_row["name"],
                            "dhis2_uid": dhis2_row["dhis2_uid"],
                            "dhis2_name": dhis2_row["dhis2_name"],
                            "lga": ephc_lga,
                            "phc_type": ephc_row.get("phc_type", ""),
                            "latitude": ephc_row.get("latitude", None),
                            "longitude": ephc_row.get("longitude", None),
                            "enrollees": ephc_row.get("enrollees", None),
                            "is_pilot": ephc_row.get("is_pilot", False),
                            "match_method": "auto_exact",
                            "match_confidence": 1.0,
                            "is_verified": True,
                        }
                    )
                    ephc_matched_ids.add(ephc_row["id"])
                    dhis2_matched_uids.add(dhis2_row["dhis2_uid"])

print(f"Exact matches found: {len(matches)}")
print(f"ePHC facilities still unmatched: {len(ephc_df) - len(ephc_matched_ids)}")
print(f"DHIS2 facilities still unmatched: {len(dhis2_df) - len(dhis2_matched_uids)}")

# %% [markdown]
# ## Step 6: Fuzzy matching for remaining facilities
#
# For facilities that didn't match exactly, use fuzzy string matching
# to find the closest name within the same LGA.

# %%
from fuzzywuzzy import fuzz, process

# Get unmatched facilities
ephc_unmatched = ephc_df[~ephc_df["id"].isin(ephc_matched_ids)]
dhis2_unmatched = dhis2_df[~dhis2_df["dhis2_uid"].isin(dhis2_matched_uids)]

print(f"Running fuzzy matching on {len(ephc_unmatched)} unmatched ePHC facilities...")

fuzzy_matches = []  # Potential matches to review

for _, ephc_row in ephc_unmatched.iterrows():
    ephc_lga = ephc_row["lga"]
    ephc_norm = ephc_row["normalized_name"]

    # Get DHIS2 candidates in the same LGA that haven't been matched yet
    dhis2_candidates = dhis2_unmatched[dhis2_unmatched["lga_mapped"] == ephc_lga]

    if len(dhis2_candidates) == 0:
        # No DHIS2 facilities left in this LGA — ePHC facility has no match
        matches.append(
            {
                "ephc_id": ephc_row["id"],
                "ephc_name": ephc_row["name"],
                "dhis2_uid": None,
                "dhis2_name": None,
                "lga": ephc_lga,
                "phc_type": ephc_row.get("phc_type", ""),
                "latitude": ephc_row.get("latitude", None),
                "longitude": ephc_row.get("longitude", None),
                "enrollees": ephc_row.get("enrollees", None),
                "is_pilot": ephc_row.get("is_pilot", False),
                "match_method": "",
                "match_confidence": 0.0,
                "is_verified": False,
            }
        )
        continue

    # Find best fuzzy match among candidates
    # process.extractOne returns: (best_match_string, score, index)
    candidate_names = dict(
        zip(dhis2_candidates["normalized_name"], dhis2_candidates.index)
    )

    result = process.extractOne(
        ephc_norm,
        candidate_names.keys(),
        scorer=fuzz.token_sort_ratio,  # Handles word order differences
    )

    if result is None:
        # No match found at all
        matches.append(
            {
                "ephc_id": ephc_row["id"],
                "ephc_name": ephc_row["name"],
                "dhis2_uid": None,
                "dhis2_name": None,
                "lga": ephc_lga,
                "phc_type": ephc_row.get("phc_type", ""),
                "latitude": ephc_row.get("latitude", None),
                "longitude": ephc_row.get("longitude", None),
                "enrollees": ephc_row.get("enrollees", None),
                "is_pilot": ephc_row.get("is_pilot", False),
                "match_method": "",
                "match_confidence": 0.0,
                "is_verified": False,
            }
        )
        continue

    best_name, score, _ = result
    # Find the DHIS2 row for this match
    dhis2_match_idx = candidate_names[best_name]
    dhis2_row = dhis2_df.loc[dhis2_match_idx]

    if score >= 85:
        # High confidence — auto-accept
        method = "auto_fuzzy"
        verified = False  # Still mark for review, but high confidence
    elif score >= 70:
        # Medium confidence — needs manual review
        method = "auto_fuzzy"
        verified = False
    else:
        # Low confidence — likely not a match
        method = "auto_fuzzy"
        verified = False

    fuzzy_matches.append(
        {
            "ephc_id": ephc_row["id"],
            "ephc_name": ephc_row["name"],
            "dhis2_uid": dhis2_row["dhis2_uid"],
            "dhis2_name": dhis2_row["dhis2_name"],
            "lga": ephc_lga,
            "phc_type": ephc_row.get("phc_type", ""),
            "latitude": ephc_row.get("latitude", None),
            "longitude": ephc_row.get("longitude", None),
            "enrollees": ephc_row.get("enrollees", None),
            "is_pilot": ephc_row.get("is_pilot", False),
            "match_method": method,
            "match_confidence": score / 100.0,
            "is_verified": verified,
            "score": score,  # Keep for review display
        }
    )

print(f"\nFuzzy matching complete:")
print(f"  High confidence (≥85): {sum(1 for m in fuzzy_matches if m['score'] >= 85)}")
print(
    f"  Medium confidence (70-84): {sum(1 for m in fuzzy_matches if 70 <= m['score'] < 85)}"
)
print(f"  Low confidence (<70): {sum(1 for m in fuzzy_matches if m['score'] < 70)}")

# %% [markdown]
# ## Step 7: Review fuzzy matches
#
# Look at every fuzzy match and decide: is this correct?
#
# **For each match, you decide:**
# - Keep it (correct match)
# - Reject it (not the same facility — set dhis2_uid to None)

# %%
# Display all fuzzy matches sorted by confidence (lowest first — those need most attention)
fuzzy_df = pd.DataFrame(fuzzy_matches).sort_values("score")

print("═" * 80)
print("FUZZY MATCHES — Review these carefully")
print("═" * 80)
print(f"{'Score':>5}  {'ePHC Name':<35} {'DHIS2 Name':<35} {'LGA':<15}")
print("─" * 80)

for _, row in fuzzy_df.iterrows():
    print(
        f"{row['score']:>5}  {str(row['ephc_name'])[:35]:<35} {str(row['dhis2_name'])[:35]:<35} {str(row['lga'])[:15]}"
    )

# %% [markdown]
# ### Manual corrections
#
# After reviewing the output above, add corrections here.
#
# **EDIT THIS LIST** — add the ephc_id of any WRONG matches:

# %%
# ═══════════════════════════════════════════════════════════════
# EDIT THIS: List ephc_ids where the fuzzy match is WRONG
# ═══════════════════════════════════════════════════════════════
# Look at the table above. If a match is wrong (different facilities
# that happen to have similar names), add the ephc_id here.
# Their dhis2_uid will be set to None (unmatched).

reject_ids = [
    # Example: 42,  # "Ameke HC" matched to "Amaku HC" but they're different
    # Add IDs of wrong matches here...
]

# Apply rejections
for match in fuzzy_matches:
    if match["ephc_id"] in reject_ids:
        match["dhis2_uid"] = None
        match["dhis2_name"] = None
        match["match_method"] = "manual_rejected"
        match["match_confidence"] = 0.0
        print(f"  Rejected: {match['ephc_name']} (ephc_id={match['ephc_id']})")

# Remove the temporary 'score' column and add to main matches list
for match in fuzzy_matches:
    match.pop("score", None)
    matches.append(match)

print(f"\nTotal matches after review: {len(matches)}")

# %% [markdown]
# ## Step 8: Filter to your ~260 target PHCs (optional)
#
# If you want to restrict the project to specific facilities,
# filter here. Otherwise skip this cell.

# %%
# ═══════════════════════════════════════════════════════════════
# OPTIONAL: Filter to your target facilities
# ═══════════════════════════════════════════════════════════════
# Uncomment ONE of these filtering approaches:

# Option A: Keep all facilities (no filter)
crosswalk_df = pd.DataFrame(matches)

# Option B: Filter by phc_type
# crosswalk_df = pd.DataFrame(matches)
# crosswalk_df = crosswalk_df[crosswalk_df["phc_type"] == "Type 2 - BHCPF"]

# Option C: Filter by LGA
# target_lgas = ["Enugu East", "Enugu South", "Enugu North", "Nsukka"]
# crosswalk_df = pd.DataFrame(matches)
# crosswalk_df = crosswalk_df[crosswalk_df["lga"].isin(target_lgas)]

# Option D: Filter by explicit ID list
# target_ids = [1, 5, 12, 87, 214, ...]  # Your specific PHC IDs
# crosswalk_df = pd.DataFrame(matches)
# crosswalk_df = crosswalk_df[crosswalk_df["ephc_id"].isin(target_ids)]

print(f"Facilities in final crosswalk: {len(crosswalk_df)}")
print(f"\nBy LGA:")
print(crosswalk_df.groupby("lga").size().sort_index().to_string())
print(f"\nMatched to DHIS2: {crosswalk_df['dhis2_uid'].notna().sum()}")
print(f"Not matched to DHIS2: {crosswalk_df['dhis2_uid'].isna().sum()}")

# %% [markdown]
# ## Step 9: Save the crosswalk CSV

# %%
# Define the column order for the output file
output_columns = [
    "ephc_id",
    "ephc_name",
    "dhis2_uid",
    "dhis2_name",
    "lga",
    "phc_type",
    "latitude",
    "longitude",
    "enrollees",
    "is_pilot",
    "match_method",
    "match_confidence",
    "is_verified",
]

# Save
output_path = PROJECT_ROOT / "data" / "reference" / "facility_crosswalk.csv"
crosswalk_df[output_columns].to_csv(output_path, index=False)

print(f"✓ Saved crosswalk to: {output_path}")
print(f"  Total facilities: {len(crosswalk_df)}")
print(f"  Matched to DHIS2: {crosswalk_df['dhis2_uid'].notna().sum()}")
print(f"  Unmatched: {crosswalk_df['dhis2_uid'].isna().sum()}")
print(f"\n  Next step: python scripts/load_crosswalk.py")

# %% [markdown]
# ## Step 10: Summary statistics

# %%
print("═" * 60)
print("CROSSWALK SUMMARY")
print("═" * 60)

print(f"\nTotal facilities: {len(crosswalk_df)}")
print(f"\nMatch method breakdown:")
print(crosswalk_df["match_method"].value_counts().to_string())

print(f"\nMatch confidence distribution:")
matched = crosswalk_df[crosswalk_df["match_confidence"] > 0]
if len(matched) > 0:
    print(f"  Mean: {matched['match_confidence'].mean():.2f}")
    print(f"  Min:  {matched['match_confidence'].min():.2f}")
    print(f"  Max:  {matched['match_confidence'].max():.2f}")

print(f"\nBy LGA:")
for lga in sorted(crosswalk_df["lga"].unique()):
    lga_data = crosswalk_df[crosswalk_df["lga"] == lga]
    matched_count = lga_data["dhis2_uid"].notna().sum()
    print(f"  {lga:<20} {len(lga_data):>4} total, {matched_count:>4} matched")

print(f"\n{'═' * 60}")
print("Run: python scripts/load_crosswalk.py")
print("to push this crosswalk into the Django database.")
print(f"{'═' * 60}")
