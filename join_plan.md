# Join-Based Profile Generation — 数据分析与 Join 计划

## 1. 项目概述

本项目基于 LinkedIn/Revelio 市场数据集，通过增量 Join + 逐步清洗的方式，构建**人才全景画像（Talent Profile）**和**公司全景画像（Company Profile）**，最终通过 `rcid` 桥接实现跨域关联。

---

## 2. 数据源总览

### 2.1 远程文件清单与大小

| 类别 | 文件名 | 压缩大小 | 解压大小 |
|------|--------|----------|----------|
| **招聘（按年）** | `2020_2021.csv` | 6.5G (zip) | 38G |
| | `2021_2022.csv` | 15G (zip) | 87G |
| | `2022_2023.csv` | 14G (zip) | 79G |
| | `2023_2024.csv` | 15G (zip) | 76G |
| | `2024_2025.csv` | 37G (zip) | 161G |
| **招聘（按来源）** | `postings_linkedin.csv` | 32G (gz) | 304G |
| | `postings_aggregator.csv` | 9.0G (gz) | 72G |
| | `postings_cosmos.csv` | 46G (gz) | 293G |
| **个人档案** | `individual_user.csv` | 34G (gz) | 104G |
| | `individual_positions.csv` | 115G (gz) | 397G |
| | `individual_user_education.csv` | 12G (gz) | 48G |
| | `individual_user_skills.csv` | 73G (gz) | 406G |
| **公司元数据** | `company_mapping.csv` | 6.6G (gz) | 9.5G |
| **情绪/评价** | `sentiment_individual_reviews.csv` | 6.3G (gz) | 22G |
| | `sentiment_scores.csv` | 6.3G (gz) | 2.0M |
| | `sentiment_role_lookup.csv` | 488K (gz) | 3.9M |
| **劳动力动态** | `workforce_dynamics_geo.csv` | 64K (gz) | 528K |
| **裁员记录** | `layoffs.csv` | 2.5M (gz) | 14M |
| **映射表** | `school_mapping.csv` | 248K (gz) | 1.1M |
| | `regions.csv` | 8K (gz) | 8K |
| | `postings_role_lookup_v2.csv` | 16K (gz) | 88K |
| **时间辅助** | `months.csv` | 8K (gz) | 8K |
| **Revelio 备份** | `revelio_data/individual_positions_backup.csv` | — | 87G |
| | `revelio_data/individual_user_backup.csv` | — | 23G |
| | `revelio_data/individual_user_education_backup.csv` | — | 40G |
| | `revelio_data/individual_user_skills.csv` | — | 9.6G |
| **其他** | `uki7hgqciweksqkj.csv` | — | 38G |

> 解压后总数据量约 **2.2 TB**（不含 revelio_data 备份）。

### 2.2 关键 Join Keys

| Key | 连接的表 | 用途 |
|-----|----------|------|
| `user_id` | user ↔ positions ↔ education ↔ skills | 个人全链路关联 |
| `rcid` | postings ↔ company_mapping ↔ sentiment ↔ layoffs ↔ workforce | 公司维度关联 |
| `job_id` | 各 postings 源之间 | 职位去重/追踪 |
| `role_k1500_v2` | postings ↔ role_lookup | 角色分类标准化 |
| `rsid` | education ↔ school_mapping | 学校映射 |
| `region`/`country` | school_mapping ↔ regions | 地理区域映射 |

---

## 3. 数据关系图

```
                    ┌─────────────┐
                    │   regions   │  (region → country)
                    └──────┬──────┘
                           │ country
                    ┌──────┴──────┐
                    │school_mapping│  (rsid → school info)
                    └──────┬──────┘
                           │ rsid
┌──────────┐  user_id  ┌───┴────┐  user_id  ┌────────────────────┐
│individual├──────────►│educa-  │            │individual_user     │
│_user     │           │tion    │◄───────────┤(19 cols)           │
│(19 cols) │           └────────┘            └─────────┬──────────┘
└────┬─────┘                                          │ user_id
     │ user_id                               ┌────────┴──────────┐
     ├──────────────────────────────────────►│individual_user    │
     │                                       │_skills (4 cols)   │
     │                                       └───────────────────┘
     │
     │  ┌────────────────────────────────────────────────────────┐
     └─►│individual_positions (24 cols)    ← 核心桥接表           │
        │  FK: user_id, rcid                                     │
        └──────────────┬─────────────────────────────────────────┘
                       │ rcid
                ┌──────┴──────┐
                │company_     │  (rcid → 公司主数据, 34 cols)
                │mapping      │
                └──────┬──────┘
                       │ rcid
         ┌─────────────┼─────────────┬──────────────┐
         ▼             ▼             ▼              ▼
  ┌──────────┐  ┌───────────┐ ┌────────────┐ ┌──────────────┐
  │sentiment │  │sentiment  │ │workforce   │ │layoffs       │
  │_scores   │  │_reviews   │ │_dynamics   │ │(20 cols)     │
  │(16 cols) │  │(38 cols)  │ │(25 cols)   │ └──────────────┘
  └──────────┘  └───────────┘ └────────────┘
         ▲             ▲             ▲
         │ rcid        │ rcid        │ rcid
  ┌──────┴─────────────┴─────────────┴──────┐
  │        Job Postings (union)              │
  │  2020_2021 ~ 2024_2025 (年份文件)        │
  │  postings_linkedin                       │
  │  postings_aggregator                     │
  │  postings_cosmos                         │
  └──────────────────────────────────────────┘
         ▲ role_k1500_v2
  ┌──────┴──────────────┐
  │postings_role_lookup │  (角色分类查找)
  │_v2 (4 cols)         │
  └─────────────────────┘
```

---

## 4. 增量 Join + 清洗流程

### 核心原则

1. **从叶子节点向中心 Join**：先处理基数小的 lookup 表，再处理大表
2. **每步清洗**：每次 Join 后立即清理脏数据，避免错误传播
3. **先聚合再 Join**：对 1:N 关系，先聚合为统计量再做 LEFT JOIN，避免行爆炸
4. **标记优于删除**：对可疑但非明确错误的数据，添加标记列而非直接删除

---

### Phase 0: Lookup 预处理

Lookup 表很小且无歧义，直接附加到引用它们的表上，不产生行膨胀。

| 步骤 | 操作 | Join Key | 行数变化 |
|------|------|----------|----------|
| 0a | `school_mapping` LEFT JOIN `regions` ON country | `country` | 不变 (1:1 lookup) |
| 0b | `postings_role_lookup_v2` 清洗 `empty` 值 | — | 可能减少 |
| 0c | `sentiment_role_lookup` 保留备用 | — | 不变 |
| 0d | `months` 保留备用（时间序列辅助） | — | 不变 |

**清洗规则**：
- `school_mapping` 中 `country` 在 `regions` 中找不到 → 用自身 country 填充 region
- `postings_role_lookup_v2` 中 `role_k1500_v2 = 'empty'` → 替换为 NaN

---

### Phase 1: 人才域 — 从叶子节点向中心 Join

**策略：先 join 基数小的表（education），再 join 基数大的表（skills）**

#### Step 1.0: 清洗 `individual_user`
- `user_id` 转为 str，去除空白
- 删除空 `user_id` 行

#### Step 1.1: `individual_user` LEFT JOIN `individual_user_education`

```sql
ON individual_user.user_id = individual_user_education.user_id
```

- **行数变化**: 10 users × avg 1.2 edu/user ≈ **12 行**
- **清洗规则**:
  - ❌ 删除 `user_id` 不在 user 表中的 education 行（孤儿记录）
  - ⚠️ `university_name` 为空 + `rsid` 为空 → 标记 `incomplete_education = true`
  - ⚠️ `degree` 和 `field` 同时为空 → 标记 `missing_degree_field = true`
  - ⚠️ `enddate < startdate` → 标记 `date_anomaly = true`

#### Step 1.2: LEFT JOIN `school_mapping`（Phase 0 处理后）

```sql
ON education.rsid = school_mapping.rsid
```

- **行数变化**: 不变（rsid 是 1:1 lookup）
- **清洗规则**:
  - ⚠️ `rsid` 有值但 school_mapping 中找不到 → 标记 `unmapped_school = true`
  - ✅ `rsid` 为空 → 跳过 school join，保留 NULL 列

#### Step 1.3: LEFT JOIN `individual_user_skills`

```sql
ON result.user_id = individual_user_skills.user_id
```

- **行数变化**: 显著膨胀！user 1000000 有 10 个 skills → 12 行 → **~18 行**
- **清洗规则**:
  - ❌ 删除 `skill_mapped = "empty"` 的行（无意义技能）
  - ⚠️ `skill_raw == skill_mapped` → 标记 `unmapped_skill = true`（保留）

**Phase 1 产出**: `talent_profile` 表 → **18 行 × 52 列**

---

### Phase 2: 公司域 — 先聚合，再 Join

**策略：Postings 数据量大且多源重叠，必须先 union + 去重，再 join 其他表**

#### Step 2.1: 合并所有 Postings 文件

```
UNION ALL:
  2020_2021.csv (28 cols)    postings_linkedin.csv (18 cols)
  2021_2022.csv (28 cols)    postings_aggregator.csv (18 cols)
  2022_2023.csv (28 cols)    postings_cosmos.csv (28 cols)
  2023_2024.csv (28 cols)
  2024_2025.csv (28 cols)
```

**清洗规则**:
- ❌ 删除 `rcid = 0` 的行（无公司关联，sample 中大量存在！）
- ❌ 删除 `job_id` 为 NULL 的行
- ⚠️ 同一 `job_id` 出现在多个文件 → 去重，保留信息最丰富的行
- ❌ `country`/`state`/`metro_area` = "empty" → 替换为 NULL
- ❌ `role_k1500_v2` = "empty" → 删除（无法分类的岗位）
- ⚠️ `salary` 为 NULL 但 `salary_predicted = "t"` → 标记
- ⚠️ `salary < 0` 或 `salary > 1,000,000` → 标记异常

#### Step 2.2: Postings LEFT JOIN `postings_role_lookup_v2`

```sql
ON postings.role_k1500_v2 = role_lookup.role_k1500_v2
```

- **行数变化**: 不变（lookup 是 1:1）
- **清洗**: role 在 lookup 中找不到 → 标记 `unmapped_role = true`

#### Step 2.3: LEFT JOIN `company_mapping`

```sql
ON postings.rcid = company_mapping.rcid
```

- **行数变化**: 不变（rcid 是 company 的 PK）
- **清洗**:
  - ⚠️ postings 的 rcid 在 company_mapping 中找不到 → 标记
  - ✅ 用 company_mapping 的 company 填充 postings 中空的 company 名
  - ❌ 删除 `description` 列（超长文本，节省空间）

#### Step 2.4: 聚合 postings 到公司级别

```sql
GROUP BY rcid:
  - total_postings_count
  - unique_roles_count
  - avg_salary, median_salary
  - remote_ratio
  - earliest_post, latest_post
```

#### Step 2.5: 构建 `company_profile`

```
company_mapping
  LEFT JOIN postings_agg ON rcid
  LEFT JOIN sentiment_scores ON rcid       (1:1)
  LEFT JOIN reviews_agg ON rcid            (预聚合为统计量)
  LEFT JOIN workforce_agg ON rcid          (预聚合为统计量)
  LEFT JOIN layoffs_agg ON rcid            (预聚合为统计量)
```

**关键**: `sentiment_reviews` 和 `workforce_dynamics` 必须先聚合再 join，否则会产生行爆炸。

**Phase 2 产出**: `company_profile` 表 → **10 行 × 65 列**

---

### Phase 3: 跨域 Join — 人才 ↔ 公司

#### Step 3.1: positions LEFT JOIN company_profile

```sql
ON individual_positions.rcid = company_profile.rcid
```

- **风险**: 笛卡尔膨胀！
- sample 中 positions 的 rcid（22523606, 22523607...）与 company_mapping 的 rcid（1,2,3...）**不匹配** → 全部 NULL

#### Step 3.2: 聚合 positions 到 user 级别

```sql
GROUP BY user_id:
  - num_positions
  - companies_worked (逗号分隔 rcid 列表)
  - company_names (逗号分隔公司名)
  - avg_position_salary
  - max_seniority
  - career_start, career_end
```

**避免行爆炸的关键步骤**：不直接 join positions 的明细行，而是先聚合。

#### Step 3.3: talent_profile LEFT JOIN positions_agg

```sql
ON talent_profile.user_id = positions_agg.user_id
```

**Phase 3 产出**: `final_profile` → **18 行 × 60 列**

---

### Phase 4: 最终清洗与输出

| 清洗项 | 操作 |
|--------|------|
| `"empty"` 占位符 | 统一替换为 NaN |
| 冗余列 | 删除重复列（如 `_region_lookup` 后缀） |
| 全 NULL 行 | 删除 key 列（user_id, rsid, rcid）全为 NULL 的行 |
| 薪资异常 | `salary < 0` 或 `salary > 1,000,000` → 置为 NaN |
| 列重排 | 优先展示核心字段（user, education, skills, positions） |

**最终输出**: `final_joined_profile.csv` → **18 行 × 59 列**

---

## 5. 执行顺序总结

```
Phase 0:  Lookup 预处理 (regions, school, role lookups)
            │
Phase 1:  user → +education → +school → +skills → talent_profile
          (每步后清洗)
            │
Phase 2:  postings(union+dedup) → +role_lookup → +company_mapping
          → 聚合 → +sentiment → +layoffs → +workforce → company_profile
          (每步后清洗)
            │
Phase 3:  talent_profile LEFT JOIN company_profile ON rcid
          (最终清洗)
            │
Phase 4:  输出 final_joined_profile.csv
```

---

## 6. Sample 数据 Pipeline 运行结果

### 6.1 各阶段表大小

| 表名 | 行数 | 列数 |
|------|------|------|
| `school_mapping_enriched` | 10 | 17 |
| `role_lookup_clean` | 10 | 4 |
| `user_clean` | 10 | 19 |
| `user_+education` | 12 | 31 |
| `user_+education_+school` | 12 | 48 |
| `talent_profile` (Phase 1) | 18 | 52 |
| `all_postings_union` | 80 | 33 |
| `postings_cleaned` (rcid=0, empty role 已删) | 20 | 36 |
| `postings_+role_+company` | 20 | 73 |
| `postings_agg` (公司级) | 2 | 9 |
| `company_profile` (Phase 2) | 10 | 65 |
| `positions_+company` | 10 | 89 |
| `positions_aggregated_per_user` | 8 | 8 |
| `final_profile` (Phase 3) | 18 | 60 |
| `final_cleaned` (Phase 4) | 18 | 59 |

### 6.2 清洗统计

| 清洗项 | 数量 |
|--------|------|
| 删除 rcid=0 的 postings | 40 |
| 删除 empty role 的 postings | 20 |
| 删除 skill_mapped='empty' 的技能 | 3 |
| 标记 incomplete education | 3 |
| 标记 missing degree+field | 2 |
| 标记 unmapped school | 9 |
| 标记 unmapped skill (raw==mapped) | 7 |
| 孤儿 sentiment_scores rcid | 10 |
| positions 无匹配公司 | 10 |
| talent 无匹配 positions | 18 |

---

## 7. 全量数据规模估算

### 7.1 各表估算行数

| 表名 | 解压大小 | 估算行数 |
|------|----------|----------|
| `individual_user` | 104 GB | ~5 亿 |
| `individual_positions` | 397 GB | ~13 亿 |
| `individual_user_education` | 48 GB | ~4 亿 |
| `individual_user_skills` | 406 GB | ~58 亿 |
| 年份 postings 合计 | 441 GB | ~18 亿 |
| `postings_linkedin` | 304 GB | ~12 亿 |
| `postings_aggregator` | 72 GB | ~3 亿 |
| `postings_cosmos` | 293 GB | ~12 亿 |
| `company_mapping` | 9.5 GB | ~几百万 |
| `sentiment_individual_reviews` | 22 GB | ~2000 万 |

### 7.2 各 Join 场景规模

| Join 策略 | 输出行数 | CSV 大小 | Parquet 大小 |
|-----------|----------|----------|-------------|
| **A: 人才 Profile** (user + positions + edu + skills) | ~58 亿 | ~2-3 TB | ~300-500 GB |
| **B: 公司画像** (company + postings + sentiment + layoffs) | ~45 亿 | ~3-4 TB | ~400-600 GB |
| **C: 人才-公司关联** (positions LEFT JOIN company) | ~13 亿 | ~800 GB | ~100-150 GB |
| **D: 完整 Profile** (A + C) | ~58 亿 | ~3-4 TB | ~400-600 GB |
| **E: 全量 naive cross join** | **万亿级** ⚠️ | **不可行** | **不可行** |

### 7.3 建议的数据处理路径

1. **先聚合再 join**: 将 skills 聚合为数组/列表，postings 聚合为公司级指标
2. **分域处理**: 人才域（A）和公司域（B）分别建模，通过 `rcid` 做松耦合关联
3. **存储格式**: 必须用 Parquet/Delta Lake，压缩比可达 5-8x
4. **计算引擎**: Spark/Dask/Polars（streaming），Pandas 单机无法处理全量

---

## 8. 产出文件

```
output/
├── phase0_school_mapping_enriched.csv    # Phase 0: 学校映射 + 地理信息
├── phase1_talent_profile.csv            # Phase 1: 人才画像 (user+edu+school+skills)
├── phase2_company_profile.csv           # Phase 2: 公司画像 (company+postings_agg+sentiment+layoffs)
├── phase2_postings_cleaned.csv          # Phase 2: 清洗后的 postings
├── phase3_cross_domain_join.csv         # Phase 3: 跨域 Join 结果
└── final_joined_profile.csv             # Phase 4: 最终输出
```

---

## 9. 数据分析规划

基于数据内容，建议以下分析方向：

### 9.1 招聘趋势分析
- **维度**: 年份、国家、角色、远程类型
- **指标**: 职位发布数量趋势、热门角色变化、远程占比演变

### 9.2 薪资分析
- **维度**: 角色、地区、seniority、remote_type
- **指标**: 薪资分布、预测薪资 vs 实际、薪资增长趋势

### 9.3 人才画像构建（Join-Based）
- **路径**: user → positions(轨迹) + education(背景) + skills(能力)
- **产出**: 基于 user_id 关联的完整人才 profile

### 9.4 公司分析
- **路径**: company_mapping → postings(招聘画像) + sentiment(口碑) + layoffs(裁员)
- **产出**: 公司吸引力评分、行业对比

### 9.5 劳动力流动分析
- **维度**: 地区、seniority、时间段
- **指标**: inflow/outflow 比率、平均在职时长、薪资变动
