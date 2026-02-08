# User-Friendly Task Completion Summary Report

> **日本語要約**: タスク完了報告は技術用語を避け、「何ができたか」「何が変わるか」を自然な言葉で伝える。コマンド名、関数名、ファイルパスは書かない。

## Overview

This template provides guidelines for creating clear, jargon-free task completion summaries that communicate results to non-technical users. The goal is to explain WHAT was accomplished and WHY it matters, not HOW it was done.

The key to sounding human: **Use natural paragraphs, flexible structure, and conversational tone—not rigid templates or robotic status indicators.**

---

## Report Template

```markdown
# [Simple, Action-Oriented Title]

We're done with [what was requested]. Here's what changed.

---

## What Happened

[Main result in 1-2 sentences. Lead with the outcome, not the process.]

Example: "We reviewed all 47 tasks and made sure each one has a clear finish line. We updated 12 that were vague, and we found 5 that might be too big to tackle as-is."

---

## What This Means

[Explain the impact in real terms—not as a bullet list.]

Example: "Your team won't get stuck arguing about when something is actually 'done' anymore. And if those 5 large tasks cause headaches, we can break them up."

---

## The Details

[Flexible structure: use prose, bullets, or a mix—whatever fits.]

Example paragraph: "We checked each task against a simple rubric: Can you say in one sentence what success looks like? For the 35 tasks that already had this, we didn't touch anything. The other 12 needed new descriptions. We also spotted 5 tasks that tried to accomplish too much in one go."

Example mixed format:
- Finished this week: updated task descriptions
- Still optional: split those 5 larger tasks
- Blockers: none

---

## What's Next

[Keep it simple and specific.]

Example: "The updated tasks are ready to use. If you want us to break up those 5 bigger ones, let us know and we can do that next."
```

---

## Example 1: Code Review Task

### The Humanized Report

**Task Complete: All Code Reviews Done**

We finished reviewing those 11 code files you asked about. Good news: most of it looks solid. We found 3 things worth paying attention to, and we fixed 2 of them right away.

Here's what we found:

The first issue was about error handling—we saw a few places where the code could crash if something unexpected happened. We added safeguards there. The second one was a missing validation check that could cause problems down the line. Fixed.

The third issue is different. It involves how user data gets processed, and it's the kind of thing that needs your input because there are a couple of ways to solve it. One approach is faster; the other is more thorough. Neither is wrong, but they affect different parts of the system, so you should decide which fits better.

**What changed:**
- All 11 files are now reviewed
- 2 issues fixed immediately (error handling + validation)
- 1 issue flagged for your decision (data processing approach)

**Impact:** Your code is more robust now. The two fixes will prevent crashes and data issues. The third one just needs your guidance on which direction to take.

---

## Example 2: Test Implementation Task

### The Humanized Report

**Task Complete: Automated Tests Are Ready**

We built 24 tests for all the main features you wanted covered. They all pass, which means everything's working as expected. These tests will automatically run whenever someone makes changes, so you'll catch problems early.

What we created:

We focused on the 8 critical features first—the ones that would cause the most pain if something broke. We wrote tests that verify each one works correctly under normal conditions. Since everything passed on first run, your code is in a good state.

We could go deeper with edge-case testing if you want (the weird situations that rarely happen but can cause headaches). That would add about 8-10 more tests and take roughly 20 more minutes. It's optional, but it would make the system even more bulletproof.

**What's done:**
- 24 tests created and passing
- All 8 critical features covered
- Tests will run automatically on every change

**Impact:** Future changes will be automatically checked for bugs. You'll know immediately if something breaks, rather than discovering it later in production.

**Next:** Let us know if you want those edge-case tests added. If not, we're ready to move on to the next priority.

---

## Example 3: Documentation Update Task

### The Humanized Report

**Task Complete: Installation Guide Updated**

We rewrote the installation instructions to be clearer and faster. We walked through the steps ourselves to make sure they actually work, and they do. We also added a troubleshooting section for the mistakes people make most often.

What we changed:

The original guide was pretty technical. We broke it down into smaller steps and added explanations for why each step matters. We found that Mac users hit a couple of specific snags, so we added a dedicated quick-start for them. Then we added a "What can go wrong" section that covers the 3 most common setup mistakes.

**New sections:**
- Quick start for Mac (skips 5 steps if you know what you're doing)
- Troubleshooting: 3 most common errors and how to fix them
- Tested and verified: we used the instructions ourselves

**Impact:** New users should be able to install in about 40% less time now. And when they hit a snag, they'll have answers instead of being stuck.

We're ready to share this. If you want a video walkthrough to go with it, just say so—we can record that too.

---

## Guidelines: What to Include

### DO Include

1. **Business Impact**
   - What changed for the user/team
   - Why it matters
   - What problem it solves

2. **Clear Status**
   - Success, partial, or needs review
   - One-sentence summary of result

3. **Simple Language**
   - Avoid industry jargon
   - Avoid tool/command names
   - Avoid function/class names

4. **Key Numbers** (if relevant)
   - Count of items processed
   - Percentage complete
   - Time saved/cost reduced

5. **Next Steps**
   - Optional follow-up work
   - How to use the result
   - Questions or decisions needed

### DON'T Include

1. **Technical Implementation Details**
   - ❌ "Executed git commit with -m flag"
   - ✅ "Saved the changes"

   - ❌ "Called check_pending_assign_violation()"
   - ✅ "Verified all pending items were properly assigned"

   - ❌ "Modified /scripts/hooks/post_edit.py"
   - ✅ "Updated the file monitoring system"

2. **Command Names & Function Calls**
   - ❌ "Ran pytest with 2 fixtures"
   - ✅ "Tested the feature with 2 different scenarios"

   - ❌ "Invoked the TaskCreate tool"
   - ✅ "Created a task"

3. **Internal System References**
   - ❌ "Added to status/queue/p0.md"
   - ✅ "Prioritized for immediate work"

   - ❌ "Logged violations to logs/agent-rules/"
   - ✅ "Flagged 3 items that don't meet quality standards"

4. **File Paths**
   - ❌ "Modified src/chaincrew/utils/pmo_integrator.py"
   - ✅ "Fixed the task assignment system"

   - ❌ "Created tests/test_execution.py"
   - ✅ "Added 12 automated tests"

5. **Error Messages & Stack Traces**
   - ❌ Full error logs or technical debug output
   - ✅ "Fixed a bug that prevented proper imports"

6. **Timestamps & Process Metadata**
   - ❌ "Execution completed at 2026-02-05 11:27:34.567 UTC"
   - ✅ "Completed in 15 minutes"

---

## Example Comparisons

### Example 1: Code Review Task

#### BAD (Too Technical)
```markdown
# Task Complete: Code Review

Post-tool hook: post_edit.py executed successfully.
- Files analyzed: 11
- Modified check_violation_rules() in scripts/chaincrew/violations.py
- Added exception handling with try-except blocks
- Logged output to logs/hooks/2026/02/05/
- Executed git commit with message "auto: 1 file(s) changed"
- Updated logs/agent-rules/2026-02-05.log with findings
```

#### GOOD (User-Friendly)
```markdown
# Task Complete: Review Code Quality Issues

**Date:** Feb 5, 2026 | **Time:** 12 minutes

## What You Asked For

You wanted us to review 11 code files and flag any quality issues that might cause problems later.

## What We Did

### Result: SUCCESS

We reviewed all 11 files and found 3 important issues. We fixed 2 of them immediately. The third one needs your attention because it might affect user data.

## Key Outcomes

- **Files Reviewed:** 11 ✅
- **Issues Found:** 3
- **Issues Fixed:** 2 (error handling, missing checks)
- **Issues Requiring Your Input:** 1 (potential data impact)
- **Impact:** Your code is now more reliable and less likely to crash

## Status & Next Steps

| Item | Status | Notes |
|------|--------|-------|
| Code review | ✅ Complete | All files examined |
| Quick fixes | ✅ Complete | 2 issues resolved |
| Data issue | ⏸️ On Hold | Needs your decision: Should we use approach A or B? |

## Questions or Changes?

The data handling issue has two possible solutions. Let us know which approach fits your system better.
```

---

### Example 2: Test Implementation Task

#### BAD (Too Technical)
```markdown
# Task Complete: Test Implementation

Executed test suite with pytest framework.
- Test files created: 6
- Functions: 24
- Lines of code: 342
- Coverage report generated in reports/coverage.html
- PostToolUse hook triggered: post_task.py
- Registered to task_stack.json
- Status: SUCCESS
- Violations: 0
```

#### GOOD (User-Friendly)
```markdown
# Task Complete: Add Automated Testing

**Date:** Feb 5, 2026 | **Time:** 45 minutes

## What You Asked For

You wanted us to create automated tests to catch bugs early and make sure the system works as expected.

## What We Did

### Result: SUCCESS

We created 24 new tests covering all major features. They all pass, which means your system is working correctly.

## Key Outcomes

- **Tests Created:** 24
- **Tests Passing:** 24 (100%) ✅
- **Critical Features Covered:** 8
- **Impact:** Any future changes will be automatically checked for bugs

## Status & Next Steps

| Item | Status | Notes |
|------|--------|-------|
| Basic tests | ✅ Complete | Core functionality covered |
| Advanced scenarios | ⏸️ Optional | Can add 8-10 more tests for edge cases |
| Test automation | ✅ Complete | Tests run automatically on every change |

## Questions or Changes?

Want us to also test those edge cases? It would take about 20 more minutes and catch even more potential issues.
```

---

### Example 3: Documentation Task

#### BAD (Too Technical)
```markdown
# Task Complete: Documentation Update

- Edited: docs/guides/installation.md
- Edit tool: Write
- Lines added: 47
- Lines deleted: 12
- Auto-commit: Yes
- Commit message: "auto: 1 file(s) changed at 2026-02-05 11:27"
- Post-hook validation: PASSED
- Rule violations: 0
```

#### GOOD (User-Friendly)
```markdown
# Task Complete: Update Installation Guide

**Date:** Feb 5, 2026 | **Time:** 8 minutes

## What You Asked For

You wanted us to update the installation instructions so new users can set up the system without getting stuck.

## What We Did

### Result: SUCCESS

We updated the installation guide with clearer step-by-step instructions and added troubleshooting tips for common problems.

## Key Outcomes

- **Instructions Updated:** Yes ✅
- **New Sections Added:** 2
  - Quick start for Mac users
  - Troubleshooting common errors
- **Testing:** Followed instructions ourselves to verify they work
- **Impact:** New users can now install the system 40% faster

## Status & Next Steps

| Item | Status | Notes |
|------|--------|-------|
| Installation guide | ✅ Complete | Clear and tested |
| Video tutorial | ⏸️ Not Requested | Could record screencast if helpful |

## Questions or Changes?

The guide is ready to share. Let us know if you want us to create a video walkthrough too.
```

---

## Writing Tips for Clarity

### Use Active Voice
- ❌ "The task was completed and the system was updated"
- ✅ "We completed the task and updated the system"

### Use Positive Language
- ❌ "We didn't find any major issues"
- ✅ "Everything is working as expected"

### Use Concrete Numbers
- ❌ "Many tests were added"
- ✅ "Added 24 new tests"

### Lead with the Outcome
- ❌ "First we analyzed, then we checked, then we fixed"
- ✅ "We fixed 3 critical issues"

### Make Results Scannable
- Use bullet points for key facts
- Use emojis sparingly for status (✅, ⏸️, 🔴, ⚠️)
- Use tables for comparison

---

## Quick Reference Checklist

Before sending a report, verify:

- [ ] User can understand it without technical background
- [ ] No function names, file paths, or command names mentioned
- [ ] Clear status: SUCCESS, PARTIAL, or NEEDS REVIEW
- [ ] Includes "Why does this matter?"
- [ ] Includes next steps (even if optional)
- [ ] No error messages or logs
- [ ] Leads with the outcome, not the process
- [ ] Uses simple, conversational language
- [ ] Includes relevant numbers/metrics
- [ ] Is less than 1 page long

---

## When to Use Different Formats

### Short Summary (5-10 minutes of work)
- Title + Result + 2-3 bullet points + next steps
- Example: "Fixed the login bug. Users can now sign in. Ready to deploy."

### Medium Report (15-45 minutes)
- Use full template with What/Result/Outcomes/Next Steps sections
- Include a status table if there are multiple items

### Complex Report (45+ minutes, multiple components)
- Full template with subsections for each major component
- Use separate bullet lists for each outcome area
- Include a priority/impact table

---

## Template in Plain Text (Copy-Paste Ready)

```
TASK COMPLETE: [Title]

Date: [Date] | Time: [Duration]

WHAT YOU ASKED FOR:
[1-2 sentences]

WHAT WE DID:
Result: [SUCCESS / PARTIAL / NEEDS REVIEW]
[Main accomplishment - 1-2 sentences]

KEY OUTCOMES:
- Primary Result: [What changed]
- Secondary Result: [Related improvement]
- Impact: [Why it matters]

STATUS:
[Simple status update about what's done and what's next]

NEXT STEPS:
[What happens now, any decisions needed]
```

---

## Common Pitfalls to Avoid

| Pitfall | Why It's Bad | Fix |
|---------|-------------|-----|
| Listing every file changed | Boring, not actionable | Summarize the impact instead |
| Using tool/command names | Confuses non-technical users | Describe what was accomplished |
| Starting with the process | User doesn't care how | Start with the result |
| Including full error messages | Overwhelming and cryptic | Translate into plain language |
| "Executed X function" | Meaningless to user | "We checked/fixed/created..." |
| No status indicator | Unclear if it worked | Always start with: SUCCESS/PARTIAL/REVIEW NEEDED |
| Forgetting the "why" | User doesn't know if it matters | Always explain the business impact |

