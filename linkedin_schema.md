# Dataset Schema Documentation

Detailed schema information for the LinkedIn and Revelio market data.

## 1. Job Postings Data

These files contain job advertisements collected from various sources, organized by year and source.

### Files
- `2020_2021.csv` ... `2024_2025.csv` (Annual batches)
- `postings_aggregator.csv`
- `postings_cosmos.csv`
- `postings_linkedin.csv`

### Schema
| Field Name | Description | Example |
| :--- | :--- | :--- |
| `job_id` | Unique identifier for the job posting | 5574047935 |
| `rcid` | Revelio Company ID | 0 |
| `ultimate_parent_rcid` | RCID of the highest corporate parent | 3 |
| `post_date` | Date the job was posted | 2020-12-24 |
| `remove_date` | Date the job was removed/filled | 2021-06-24 |
| `company` | Name of the hiring company | Ajinga |
| `country` | Country location | China |
| `state` | State or province | Shanghai |
| `metro_area` | Metropolitan area | shanghai metropolitan area |
| `role_k1500_v2` | Standardized role classification (1500 categories) | product marketing |
| `role_k17000_v3` | Granular role classification (17000 categories) | Product Management Executive |
| `onet_code` | O*NET Standard Occupational Classification code | 11-2021.00 |
| `salary` | Estimated or provided annual salary | 27243.45 |
| `salary_min` / `max` | Salary range boundaries | - |
| `salary_predicted` | Boolean flag if salary is estimated by model | t |
| `remote_type` | Remote work status | Fully in Office |
| `expected_hires` | Predicted number of hires for this post | 0.235 |
| `source_*` (multiple) | Booleans for source platforms (linkedin, indeed, zhaopin, etc.) | t/f |

---

## 2. Individual Talent Data

Detailed career trajectories, education, and skills for individuals.

### Files
- `individual_user.csv`
- `individual_positions.csv`
- `individual_user_education.csv`
- `individual_user_skills.csv`
- `revelio_data/individual_positions_backup.csv` (Extended fields)

### User Profile (`individual_user.csv`)
| Field Name | Description |
| :--- | :--- |
| `user_id` | Unique identifier for the individual |
| `fullname` | Person's name |
| `f_prob` / `m_prob` | Gender probability (Female/Male) |
| `white_prob` etc. | Ethnicity probabilities |
| `prestige` | Normalized prestige score based on background |
| `highest_degree` | Highest educational attainment (e.g., Associate) |
| `sex_predicted` | Final predicted gender |
| `ethnicity_predicted`| Final predicted ethnicity |
| `numconnections` | Number of connections on professional network |

### Career History (`individual_positions.csv`)
| Field Name | Description |
| :--- | :--- |
| `user_id` | Links to user profile |
| `position_id` | Unique identifier for the work experience |
| `startdate` / `enddate` | Duration of the role |
| `role_k1500_v2` | Standardized job role |
| `seniority` | Seniority level (integer) |
| `salary` | Estimated salary in that position |
| `position_number` | Sequence in user's career |
| `total_compensation` | Salary plus additional benefits |

### Education & Skills
- **Education**: Links `user_id` to `university_name`, `degree`, `field`, and dates.
- **Skills**: Links `user_id` to `skill_raw` and `skill_mapped` (standardized skill).

### Mapping & Lookups
- **Schools** (`school_mapping_csv.gz`): Maps `rsid` (School ID) to `school_name`, location, and parent institutions.
- **Regions** (`regions_csv.gz`): `region`, `country` mapping.
- **Roles** (`postings_role_lookup_v2_csv.gz`): Taxonomy mapping for roles, mapping `role_k1500_v2` to broader categories like `job_category_v2`.

---

## 3. Company Metadata

### File: `company_mapping_csv`
Mapping between Revelio IDs and global financial/corporate identifiers.

| Field Name | Description |
| :--- | :--- |
| `rcid` | Primary key for company matching |
| `factset_entity_id` | FactSet financial database ID |
| `ticker` / `exchange_name`| Stock market symbol and exchange |
| `isin` / `cusip` | Securities identification numbers |
| `naics_code` | North American Industry Classification System code |
| `linkedin_url` | Company presence on social media |
| `hq_*` | Headquarters location details |
| `description` | Full text company overview |

---

## 4. Market Events & Sentiment

### Sentiment & Reviews
- **Individual Reviews** (`sentiment_individual_reviews_csv.gz`): Granular employee reviews.
    - Fields: `rating_overall`, `rating_work_life_balance`, `review_pros`, `review_cons`, etc.
    - Links to companies via `rcid`.
- **Company Sentiment Scores** (`sentiment_scores_csv.gz`): Aggregated sentiment metrics.
    - Fields: `management_sentiment`, `innovative_technology_sentiment`, `culture_sentiment`, etc.

### Workforce Dynamics (`workforce_dynamics_geo_csv.gz`)
Aggregated workforce movement metrics by geography and seniority.
- **Fields**: `count`, `inflow`, `outflow` (movement), `salary`, `duration`, `datemonth`.

### Layoffs (`layoffs.csv`)
Historical record of company layoff events.
- `notice_date`, `layoff_date`: Key event dates.
- `num_employees`: Count of affected staff.

### Time Helper (`months.csv`)
- Simple time-series helper linking `month` to `next_month`.
