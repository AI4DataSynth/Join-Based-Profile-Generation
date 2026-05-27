#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Incremental Join + Cleaning Pipeline
=====================================
Joins all sample data files step by step, cleaning at each stage.

Phase 0: Lookup preprocessing
Phase 1: Person domain (user -> education -> school -> skills)
Phase 2: Company domain (postings union -> dedup -> company -> aggregate -> sentiment/layoffs)
Phase 3: Cross-domain join (talent LEFT JOIN company)
Phase 4: Final cleanup and output
"""

import pandas as pd
import numpy as np
import os
import warnings

warnings.filterwarnings('ignore')

SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'samples')
OUTPUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
os.makedirs(OUTPUT, exist_ok=True)

# Tracking stats
stats = {}


def log(msg):
    print("[Pipeline] " + msg)


def track(name, df):
    """Track dataframe stats and log them."""
    stats[name] = {'rows': len(df), 'cols': len(df.columns)}
    log("  {} -> {} rows x {} cols".format(name, len(df), len(df.columns)))
    return df


def mark_empty(series, col_name):
    """Replace string 'empty' and 'EMPTY' with NaN."""
    return series.replace(['empty', 'EMPTY', ''], np.nan)


# ============================================================
# LOAD ALL SAMPLE DATA
# ============================================================
log("=" * 60)
log("Loading all sample files...")
log("=" * 60)

def load(filename):
    path = os.path.join(SAMPLES, filename)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    log("  Loaded {}: {} rows x {} cols".format(filename, len(df), len(df.columns)))
    return df

# Person domain
user = load('individual_user_sample.csv')
positions = load('individual_positions_sample.csv')
education = load('individual_user_education_sample.csv')
skills = load('individual_user_skills_sample.csv')

# Company domain
company_mapping = load('company_mapping_sample.csv')
sentiment_scores = load('sentiment_scores_sample.csv')
sentiment_reviews = load('sentiment_individual_reviews_sample.csv')
workforce = load('workforce_dynamics_geo_sample.csv')
layoffs = load('layoffs_sample.csv')

# Postings
postings_2020_2021 = load('2020_2021_sample.csv')
postings_2021_2022 = load('2021_2022_sample.csv')
postings_2022_2023 = load('2022_2023_sample.csv')
postings_2023_2024 = load('2023_2024_sample.csv')
postings_2024_2025 = load('2024_2025_sample.csv')
postings_linkedin = load('postings_linkedin_sample.csv')
postings_aggregator = load('postings_aggregator_sample.csv')
postings_cosmos = load('postings_cosmos_sample.csv')

# Lookup tables
school_mapping = load('school_mapping_sample.csv')
regions = load('regions_sample.csv')
role_lookup = load('postings_role_lookup_v2_sample.csv')
sentiment_role_lookup = load('sentiment_role_lookup_sample.csv')
months = load('months_sample.csv')

log("\nAll files loaded.\n")


# ============================================================
# PHASE 0: LOOKUP PREPROCESSING
# ============================================================
log("=" * 60)
log("PHASE 0: Lookup Preprocessing")
log("=" * 60)

# 0a: Enrich school_mapping with region info from regions table
log("\nStep 0a: school_mapping LEFT JOIN regions ON country")
school_mapping_enriched = school_mapping.merge(
    regions,
    left_on='country',
    right_on='country',
    how='left',
    suffixes=('', '_region_lookup')
)
# Check for mismatches
school_no_region = school_mapping_enriched['country'].notna() & school_mapping_enriched['region'].isna()
n_no_region = school_no_region.sum()
if n_no_region > 0:
    log("  WARNING: {} schools have country not found in regions table".format(n_no_region))
    # Try to use the country column from school_mapping itself
    school_mapping_enriched.loc[school_no_region, 'region'] = \
        school_mapping_enriched.loc[school_no_region, 'country']
track('school_mapping_enriched', school_mapping_enriched)

# 0b: Clean role_lookup
log("\nStep 0b: Clean postings_role_lookup_v2")
role_lookup['role_k1500_v2'] = mark_empty(role_lookup['role_k1500_v2'], 'role_k1500_v2')
role_lookup_clean = role_lookup.dropna(subset=['role_k1500_v2'])
track('role_lookup_clean', role_lookup_clean)

# 0c: Clean sentiment_role_lookup
log("\nStep 0c: Clean sentiment_role_lookup")
sentiment_role_lookup_clean = sentiment_role_lookup.copy()
track('sentiment_role_lookup_clean', sentiment_role_lookup_clean)

# 0d: months - just validate
log("\nStep 0d: Validate months table")
track('months', months)

# Save Phase 0 outputs
school_mapping_enriched.to_csv(os.path.join(OUTPUT, 'phase0_school_mapping_enriched.csv'), index=False)

log("\nPhase 0 complete.\n")


# ============================================================
# PHASE 1: PERSON DOMAIN (Incremental Join)
# ============================================================
log("=" * 60)
log("PHASE 1: Person Domain Join")
log("=" * 60)

# Clean user data
log("\nStep 1.0: Clean individual_user")
user['user_id'] = user['user_id'].astype(str).str.strip()
user_clean = user[user['user_id'] != ''].copy()
track('user_clean', user_clean)

# Step 1.1: user LEFT JOIN education
log("\nStep 1.1: user LEFT JOIN education ON user_id")
education['user_id'] = education['user_id'].astype(str).str.strip()
edu_orphan = education[~education['user_id'].isin(user_clean['user_id'])]
if len(edu_orphan) > 0:
    log("  DELETE: {} orphan education rows (user_id not in user table)".format(len(edu_orphan)))
education_clean = education[education['user_id'].isin(user_clean['user_id'])].copy()

# Mark incomplete education
education_clean['incomplete_education'] = (
    (education_clean['university_name'].str.strip() == '') &
    (education_clean['rsid'].str.strip() == '')
)
education_clean['missing_degree_field'] = (
    (education_clean['degree'].str.strip() == '') &
    (education_clean['field'].str.strip() == '')
)

# Check date anomalies
def parse_date_safe(d):
    try:
        return pd.to_datetime(d, errors='coerce')
    except:
        return pd.NaT

edu_start = education_clean['startdate'].apply(parse_date_safe)
edu_end = education_clean['enddate'].apply(parse_date_safe)
date_anomalies = (edu_start.notna() & edu_end.notna()) & (edu_end < edu_start)
n_date_anomaly = date_anomalies.sum()
education_clean['date_anomaly'] = False
education_clean.loc[date_anomalies, 'date_anomaly'] = True
if n_date_anomaly > 0:
    log("  WARNING: {} education rows have enddate < startdate".format(n_date_anomaly))

n_incomplete = education_clean['incomplete_education'].sum()
n_missing_deg = education_clean['missing_degree_field'].sum()
log("  Marked {} incomplete education rows (no university + no rsid)".format(n_incomplete))
log("  Marked {} rows with missing degree AND field".format(n_missing_deg))

user_edu = user_clean.merge(education_clean, on='user_id', how='left')
track('user_+education', user_edu)

# Step 1.2: LEFT JOIN school_mapping
log("\nStep 1.2: result LEFT JOIN school_mapping ON rsid")
school_mapping_enriched['rsid'] = school_mapping_enriched['rsid'].astype(str).str.strip()

# Mark unmapped schools
edu_rsids = set(education_clean['rsid'].str.strip().unique()) - {'', 'nan'}
school_rsids = set(school_mapping_enriched['rsid'].unique()) - {'', 'nan'}
unmapped_rsids = edu_rsids - school_rsids
if unmapped_rsids:
    log("  WARNING: {} rsid values in education not found in school_mapping: {}".format(
        len(unmapped_rsids), list(unmapped_rsids)[:5]))

user_edu_school = user_edu.merge(
    school_mapping_enriched,
    on='rsid',
    how='left',
    suffixes=('', '_school')
)
user_edu_school['unmapped_school'] = (
    (user_edu_school['rsid'].str.strip() != '') &
    (user_edu_school['rsid'].str.strip() != 'nan') &
    (user_edu_school['school_name'].isna())
)
n_unmapped = user_edu_school['unmapped_school'].sum()
if n_unmapped > 0:
    log("  {} rows with unmapped school".format(n_unmapped))
track('user_+education_+school', user_edu_school)

# Step 1.3: LEFT JOIN skills
log("\nStep 1.3: result LEFT JOIN skills ON user_id")
skills['user_id'] = skills['user_id'].astype(str).str.strip()

# Clean skills
skills_clean = skills.copy()
skills_clean['skill_mapped'] = mark_empty(skills_clean['skill_mapped'], 'skill_mapped')
n_empty_skill = (skills_clean['skill_mapped'].isna()).sum()
log("  DELETE: {} skills with skill_mapped='empty'".format(n_empty_skill))
skills_clean = skills_clean[skills_clean['skill_mapped'].notna()].copy()

skills_clean['unmapped_skill'] = (
    skills_clean['skill_raw'].str.strip() == skills_clean['skill_mapped'].str.strip()
)
n_unmapped_skill = skills_clean['unmapped_skill'].sum()
log("  Marked {} skills where raw == mapped (unmapped)".format(n_unmapped_skill))

talent_profile = user_edu_school.merge(
    skills_clean,
    on='user_id',
    how='left',
    suffixes=('', '_skill')
)
track('talent_profile (Phase 1 final)', talent_profile)

# Save Phase 1
talent_profile.to_csv(os.path.join(OUTPUT, 'phase1_talent_profile.csv'), index=False)
log("\nPhase 1 complete.\n")


# ============================================================
# PHASE 2: COMPANY DOMAIN
# ============================================================
log("=" * 60)
log("PHASE 2: Company Domain Join")
log("=" * 60)

# Step 2.1: Union all postings
log("\nStep 2.1: Union all postings files")

# Yearly postings have the same schema
yearly_postings = [
    postings_2020_2021, postings_2021_2022, postings_2022_2023,
    postings_2023_2024, postings_2024_2025
]
for i, df in enumerate(yearly_postings):
    df['_source_file'] = 'yearly_{}'.format(i)
yearly_union = pd.concat(yearly_postings, ignore_index=True, sort=False)
track('yearly_postings_union', yearly_union)

# Source-specific postings
postings_linkedin['_source_file'] = 'linkedin'
postings_aggregator['_source_file'] = 'aggregator'
postings_cosmos['_source_file'] = 'cosmos'

# Align schemas and union all
all_postings_list = yearly_postings + [postings_linkedin, postings_aggregator, postings_cosmos]
all_postings = pd.concat(all_postings_list, ignore_index=True, sort=False)
track('all_postings_union', all_postings)

# Clean postings
log("\nStep 2.1b: Clean postings")
all_postings['rcid'] = all_postings['rcid'].astype(str).str.strip()
all_postings['job_id'] = all_postings['job_id'].astype(str).str.strip()

# Delete rcid = 0
rcid_zero = all_postings['rcid'].isin(['0', ''])
n_rcid_zero = rcid_zero.sum()
log("  DELETE: {} postings with rcid=0 (no company association)".format(n_rcid_zero))
all_postings = all_postings[~rcid_zero].copy()

# Delete empty job_id
empty_jid = all_postings['job_id'].isin(['', 'nan'])
n_empty_jid = empty_jid.sum()
log("  DELETE: {} postings with empty job_id".format(n_empty_jid))
all_postings = all_postings[~empty_jid].copy()

# Clean 'empty' string values
for col in ['country', 'state', 'metro_area']:
    if col in all_postings.columns:
        all_postings[col] = mark_empty(all_postings[col], col)

# Determine role column name (varies by source)
role_col = None
for c in ['role_k1500_v2', 'role_k1500']:
    if c in all_postings.columns:
        role_col = c
        break

if role_col:
    all_postings[role_col] = mark_empty(all_postings[role_col], role_col)
    n_empty_role = all_postings[role_col].isna().sum()
    log("  DELETE: {} postings with empty role".format(n_empty_role))
    all_postings = all_postings[all_postings[role_col].notna()].copy()

# Dedup by job_id (keep the row with most non-null values)
n_before_dedup = len(all_postings)
all_postings['_nonnull_count'] = all_postings.notna().sum(axis=1)
all_postings = all_postings.sort_values('_nonnull_count', ascending=False)
all_postings = all_postings.drop_duplicates(subset='job_id', keep='first')
all_postings = all_postings.drop(columns=['_nonnull_count'])
n_after_dedup = len(all_postings)
log("  DEDUP: {} -> {} postings by job_id ({} duplicates removed)".format(
    n_before_dedup, n_after_dedup, n_before_dedup - n_after_dedup))

# Mark salary issues
if 'salary' in all_postings.columns:
    salary_numeric = pd.to_numeric(all_postings['salary'], errors='coerce')
    all_postings['salary_missing'] = salary_numeric.isna()
    all_postings['salary_negative'] = salary_numeric < 0
    all_postings['salary_extreme'] = salary_numeric > 1000000
    n_salary_missing = all_postings['salary_missing'].sum()
    n_salary_negative = all_postings['salary_negative'].sum()
    n_salary_extreme = all_postings['salary_extreme'].sum()
    log("  Salary issues: {} missing, {} negative, {} extreme (>1M)".format(
        n_salary_missing, n_salary_negative, n_salary_extreme))

track('postings_cleaned', all_postings)

# Step 2.2: Postings LEFT JOIN role_lookup
log("\nStep 2.2: postings LEFT JOIN role_lookup")
if role_col and role_col in all_postings.columns:
    postings_with_role = all_postings.merge(
        role_lookup_clean,
        left_on=role_col,
        right_on='role_k1500_v2',
        how='left',
        suffixes=('', '_lookup')
    )
    postings_with_role['unmapped_role'] = postings_with_role['job_category_v2'].isna()
    n_unmapped = postings_with_role['unmapped_role'].sum()
    log("  {} postings with unmapped role".format(n_unmapped))
    track('postings_+role_lookup', postings_with_role)
else:
    postings_with_role = all_postings
    log("  SKIP: no role column found for lookup join")

# Step 2.3: LEFT JOIN company_mapping
log("\nStep 2.3: postings LEFT JOIN company_mapping ON rcid")
company_mapping['rcid'] = company_mapping['rcid'].astype(str).str.strip()

# Drop the massive description column for space
company_mapping_slim = company_mapping.drop(
    columns=['description'], errors='ignore'
)
log("  Dropped 'description' column from company_mapping (too long)")

postings_company = postings_with_role.merge(
    company_mapping_slim,
    on='rcid',
    how='left',
    suffixes=('_posting', '_company')
)
postings_company['unmapped_company'] = postings_company['company_company'].isna() & \
    postings_company['company_posting'].isna()
n_unmapped_co = postings_company['unmapped_company'].sum()
log("  {} postings with unmapped company (rcid not in company_mapping)".format(n_unmapped_co))

# Fill company name from mapping where missing
if 'company_posting' in postings_company.columns and 'company_company' in postings_company.columns:
    mask = postings_company['company_posting'].isna() | (postings_company['company_posting'] == '')
    postings_company.loc[mask, 'company_posting'] = postings_company.loc[mask, 'company_company']

track('postings_+role_+company', postings_company)

# Step 2.4: Aggregate postings to company level
log("\nStep 2.4: Aggregate postings to company level")
agg_dict = {}
if 'salary' in postings_company.columns:
    postings_company['_salary_num'] = pd.to_numeric(postings_company['salary'], errors='coerce')
    agg_dict['_salary_num'] = ['mean', 'median', 'count']

postings_agg = postings_company.groupby('rcid').agg(
    total_postings=('job_id', 'count'),
    unique_roles=(role_col, 'nunique') if role_col and role_col in postings_company.columns else ('job_id', 'count'),
).reset_index()

# Add salary aggregation if available
if '_salary_num' in postings_company.columns:
    salary_agg = postings_company.groupby('rcid')['_salary_num'].agg(
        avg_salary='mean',
        median_salary='median',
        postings_with_salary='count'
    ).reset_index()
    postings_agg = postings_agg.merge(salary_agg, on='rcid', how='left')

# Add remote ratio if available
if 'remote_type' in postings_company.columns:
    def remote_ratio(group):
        total = len(group)
        if total == 0:
            return 0
        remote = group.str.lower().str.contains('remote', na=False).sum()
        return remote / total
    remote_agg = postings_company.groupby('rcid')['remote_type'].agg(remote_ratio).reset_index()
    postings_agg = postings_agg.merge(remote_agg, on='rcid', how='left')

# Date range
if 'post_date' in postings_company.columns:
    date_agg = postings_company.groupby('rcid')['post_date'].agg(
        earliest_post='min',
        latest_post='max'
    ).reset_index()
    postings_agg = postings_agg.merge(date_agg, on='rcid', how='left')

track('postings_agg (company level)', postings_agg)

# Step 2.5: Build company_profile
log("\nStep 2.5: Build company_profile = company_mapping + aggregates + sentiment + layoffs + workforce")

# Clean sentiment_scores
sentiment_scores['rcid'] = sentiment_scores['rcid'].astype(str).str.strip()

# Clean layoffs
layoffs['rcid'] = layoffs['rcid'].astype(str).str.strip()

# Clean workforce
workforce['rcid'] = workforce['rcid'].astype(str).str.strip()

# Aggregate sentiment_reviews to company level (avoid 1:N explosion)
log("  Aggregating sentiment_reviews to company-level stats...")
sentiment_reviews['rcid'] = sentiment_reviews['rcid'].astype(str).str.strip()
reviews_agg = sentiment_reviews.groupby('rcid').agg(
    review_count=('review_id', 'count'),
    avg_rating_overall=('rating_overall', lambda x: pd.to_numeric(x, errors='coerce').mean()),
    avg_rating_work_life=('rating_work_life_balance', lambda x: pd.to_numeric(x, errors='coerce').mean()),
).reset_index()
track('reviews_aggregated', reviews_agg)

# Aggregate workforce to company level
log("  Aggregating workforce_dynamics to company-level stats...")
workforce_agg = workforce.groupby('rcid').agg(
    workforce_records=('rcid', 'count'),
    total_inflow=('inflow', lambda x: pd.to_numeric(x, errors='coerce').sum()),
    total_outflow=('outflow', lambda x: pd.to_numeric(x, errors='coerce').sum()),
    avg_salary_workforce=('salary', lambda x: pd.to_numeric(x, errors='coerce').mean()),
).reset_index()
track('workforce_aggregated', workforce_agg)

# Aggregate layoffs to company level
log("  Aggregating layoffs to company-level stats...")
layoffs_agg = layoffs.groupby('rcid').agg(
    layoff_events=('rcid', 'count'),
    total_laid_off=('num_employees', lambda x: pd.to_numeric(x, errors='coerce').sum()),
).reset_index()
track('layoffs_aggregated', layoffs_agg)

# Build company_profile incrementally
company_profile = company_mapping_slim.copy()

# + postings aggregate
company_profile = company_profile.merge(postings_agg, on='rcid', how='left')
# + sentiment scores (1:1)
company_profile = company_profile.merge(sentiment_scores, on='rcid', how='left', suffixes=('', '_sentiment'))
# + reviews aggregate
company_profile = company_profile.merge(reviews_agg, on='rcid', how='left')
# + workforce aggregate
company_profile = company_profile.merge(workforce_agg, on='rcid', how='left')
# + layoffs aggregate
company_profile = company_profile.merge(layoffs_agg, on='rcid', how='left')

# Mark orphan records
sentiment_rcids = set(sentiment_scores['rcid'].unique())
company_rcids = set(company_mapping_slim['rcid'].unique())
orphan_sentiment = sentiment_rcids - company_rcids
if orphan_sentiment:
    log("  WARNING: {} sentiment_scores rcids not in company_mapping (orphans): {}".format(
        len(orphan_sentiment), list(orphan_sentiment)[:5]))

track('company_profile (Phase 2 final)', company_profile)

# Save Phase 2
company_profile.to_csv(os.path.join(OUTPUT, 'phase2_company_profile.csv'), index=False)
all_postings.to_csv(os.path.join(OUTPUT, 'phase2_postings_cleaned.csv'), index=False)
log("\nPhase 2 complete.\n")


# ============================================================
# PHASE 3: CROSS-DOMAIN JOIN
# ============================================================
log("=" * 60)
log("PHASE 3: Cross-Domain Join (Talent x Company)")
log("=" * 60)

# The bridge is individual_positions.rcid -> company_profile.rcid
log("\nStep 3.1: Clean positions and join with company_profile")
positions['rcid'] = positions['rcid'].astype(str).str.strip()
positions['user_id'] = positions['user_id'].astype(str).str.strip()

# First, get positions with company info
positions_company = positions.merge(
    company_profile,
    on='rcid',
    how='left',
    suffixes=('_pos', '_co')
)
positions_company['no_company_match'] = positions_company['company'].isna()
n_no_match = positions_company['no_company_match'].sum()
log("  {} positions have no matching company (rcid not in company_mapping)".format(n_no_match))
track('positions_+company', positions_company)

# Now join with talent_profile
# talent_profile is at the grain of user x education x skill
# positions is at the grain of user x position
# We need to join them carefully

# Option A: Add position info to talent_profile (will multiply rows)
# Option B: Aggregate positions per user first, then join

# Let's do Option B to avoid explosion
log("\nStep 3.2: Aggregate positions per user to avoid row explosion")
positions_user_agg = positions_company.groupby('user_id').agg(
    num_positions=('position_id', 'count'),
    companies_worked=('rcid', lambda x: ','.join(sorted(set(x)))),
    company_names=('company', lambda x: ','.join(sorted(set(x.dropna())))),
    avg_position_salary=('salary', lambda x: pd.to_numeric(x, errors='coerce').mean()),
    max_seniority=('seniority', lambda x: pd.to_numeric(x, errors='coerce').max()),
    career_start=('startdate', 'min'),
    career_end=('enddate', 'max'),
).reset_index()
track('positions_aggregated_per_user', positions_user_agg)

# Step 3.3: Final join - talent_profile (one row per user x edu x skill) + position aggregates
log("\nStep 3.3: talent_profile LEFT JOIN positions_agg ON user_id")
final_profile = talent_profile.merge(
    positions_user_agg,
    on='user_id',
    how='left'
)
final_profile['no_position_match'] = final_profile['num_positions'].isna()
n_no_pos = final_profile['no_position_match'].sum()
log("  {} talent rows have no matching positions".format(n_no_pos))
track('final_profile (Phase 3)', final_profile)

# Save Phase 3
final_profile.to_csv(os.path.join(OUTPUT, 'phase3_cross_domain_join.csv'), index=False)
log("\nPhase 3 complete.\n")


# ============================================================
# PHASE 4: FINAL CLEANUP & OUTPUT
# ============================================================
log("=" * 60)
log("PHASE 4: Final Cleanup")
log("=" * 60)

df = final_profile.copy()
n_before = len(df)

# 4.1: Replace 'empty' strings with NaN
log("\nStep 4.1: Replace 'empty' string placeholders with NaN")
for col in df.columns:
    if df[col].dtype == object:
        df[col] = df[col].replace(['empty', 'EMPTY', 'nan', ''], np.nan)

# 4.2: Drop duplicate/redundant columns
log("\nStep 4.2: Drop redundant columns")
redundant_cols = []
for col in df.columns:
    if col.endswith('_region_lookup') or col == 'country_region_lookup':
        redundant_cols.append(col)
# Also drop _source_file type columns
for col in df.columns:
    if col.startswith('_'):
        redundant_cols.append(col)
df = df.drop(columns=redundant_cols, errors='ignore')
log("  Dropped {} redundant columns".format(len(redundant_cols)))

# 4.3: Drop rows where all key columns are NULL
log("\nStep 4.3: Drop fully-empty rows (all key info is NULL)")
key_cols = ['user_id', 'rsid', 'rcid']
existing_key_cols = [c for c in key_cols if c in df.columns]
if existing_key_cols:
    all_null = df[existing_key_cols].isna().all(axis=1)
    n_all_null = all_null.sum()
    log("  DELETE: {} rows with all key columns NULL".format(n_all_null))
    df = df[~all_null].copy()

# 4.4: Salary sanity check
log("\nStep 4.4: Salary sanity checks")
for col in ['salary', 'avg_salary', 'median_salary', 'avg_position_salary']:
    if col in df.columns:
        num = pd.to_numeric(df[col], errors='coerce')
        negative = (num < 0).sum()
        extreme = (num > 1000000).sum()
        if negative > 0 or extreme > 0:
            log("  {} -> {} negative, {} extreme (>1M)".format(col, negative, extreme))
            df.loc[num < 0, col] = np.nan
            df.loc[num > 1000000, col] = np.nan

# 4.5: Reorder columns for readability
log("\nStep 4.5: Reorder columns")
priority_cols = [
    'user_id', 'fullname', 'sex_predicted', 'ethnicity_predicted',
    'highest_degree', 'prestige', 'numconnections',
    'user_location', 'user_country',
    # Education
    'university_name', 'degree', 'field', 'school_name',
    'incomplete_education', 'unmapped_school',
    # Skills
    'skill_raw', 'skill_mapped', 'unmapped_skill',
    # Positions
    'num_positions', 'companies_worked', 'company_names',
    'avg_position_salary', 'max_seniority', 'career_start', 'career_end',
]
existing_priority = [c for c in priority_cols if c in df.columns]
other_cols = [c for c in df.columns if c not in existing_priority]
df = df[existing_priority + other_cols]

track('final_cleaned', df)

# Save final output
output_path = os.path.join(OUTPUT, 'final_joined_profile.csv')
df.to_csv(output_path, index=False)
log("\nFinal output saved to: {}".format(output_path))


# ============================================================
# SUMMARY REPORT
# ============================================================
log("\n" + "=" * 60)
log("PIPELINE SUMMARY")
log("=" * 60)
log("\nIntermediate table sizes:")
log("{:<40} {:>8} {:>8}".format("Table", "Rows", "Cols"))
log("-" * 58)
for name, s in stats.items():
    log("{:<40} {:>8} {:>8}".format(name, s['rows'], s['cols']))

log("\nFinal output: {} rows x {} cols".format(len(df), len(df.columns)))
log("Saved to: {}".format(output_path))
log("\nAll intermediate files saved to: {}".format(OUTPUT))
log("\nDone!")
