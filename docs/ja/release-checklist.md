# Release Checklist

**Created:** 2026-01-04
**Author:** QA Lead
**Purpose:** Document mandatory pre-release checks to prevent quality issues

---

## Usage

1. Confirm the file path for the release target
2. Execute check items in order below
3. All items PASS = GO for release
4. Any FAIL = Fix and re-check

---

## Gate 4.5: Platform Compatibility Check

### CHECK-1: Markdown Table Residual Check (Mandatory, Highest Priority)

**Owner:** Platform Compatibility Specialist / Deliverable Checker
**Background:** Some platforms do not render Markdown tables correctly

**Check method:**
```bash
python3 /scripts/check-tables.py [target-file-path]
```

**Criteria:**
- Result "[OK] No tables" → PASS
- Result "[ERROR] Tables detected" → FAIL (fix required)

**Checklist:**
- [ ] check-tables.py executed
- [ ] Result: PASS / FAIL

---

### CHECK-2: Content Quality Score Check

**Owner:** Content Quality Checker

**Criteria:**
- Quality score 7/10 or above → PASS
- Quality score 4-6/10 → Needs improvement
- Quality score 3/10 or below → FAIL

**Checklist:**
- [ ] Content Quality Checker executed
- [ ] Quality score: ___/10
- [ ] Result: PASS / FAIL

---

### CHECK-3: Configuration Verification

**Owner:** QA Lead

**Checklist:**
- [ ] Release configuration verified
- [ ] Configuration matches specification
- [ ] All settings documented

---

### CHECK-4: Asset Preparation Check

**Owner:** Asset Designer

**Checklist:**
- [ ] Required assets listed in specification
- [ ] All assets prepared and validated

---

### CHECK-5: Content Boundary Clarity

**Owner:** Content QA Specialist

**Checklist:**
- [ ] Content boundaries are clear
- [ ] No internal notes or drafts remain in output

---

### CHECK-6: Prohibited Terms Check

**Owner:** Legal Compliance Checker

**Check method:**
```bash
grep -E '(guaranteed|100%|absolute)' [target-file-path]
```

**Checklist:**
- [ ] Prohibited terms check executed
- [ ] Detected terms: none / found
- [ ] Result: PASS / FAIL

---

## Final Decision

**Overall:**
- All items PASS → **GO (release approved)**
- 1+ FAIL → **NO-GO (fix and re-check)**

---

## Violation History (Lessons Learned)

Record past quality issues here to prevent recurrence.

Example:
- [DATE]: [Issue summary]
- [DATE]: [Issue summary]

**This checklist was born from past failures. Do not repeat them.**

---

**Last updated:** 2026-01-04
**Owner:** QA Lead
