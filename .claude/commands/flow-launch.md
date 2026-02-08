---
description: ローンチフローを強制実行（Gate 4 → Gate 5 → Deploy）
allowed-tools: Read, Edit, Write, Glob, Grep, Task
argument-hint: [product-name]
---

# Launch Flow Execution

**Absolute rule: Do NOT skip gates.**

## Input
Product: $ARGUMENTS

## Pre-checks
- Product file: Verify exists in `/products/`
- Gate 1-3: Verify completed

## Mandatory Flow

### Step 1: Operations Lead (Gate 4 Review)
```
Read /agents/operations-lead.md
Task(prompt="You are the Operations Lead. [include definition]\n\nTask: Gate 4 Review - System build verification\n\nProduct: $ARGUMENTS\n\nChecklist:\n- Platform configuration\n- Payment system setup\n- Delivery system setup\n- Automation flow setup")
```
→ Receive Gate 4 result (if FAIL, fix issues)

### Step 2: Launch Planner
```
Read /agents/launch-planner.md
Task(prompt="You are the Launch Planner. [include definition]\n\nTask: Launch plan creation\n\nProduct: $ARGUMENTS")
```
→ Receive launch plan

### Step 3: CEO (Gate 5 Review)
```
Read /agents/ceo.md
Task(prompt="You are the CEO. [include definition]\n\nTask: Gate 5 Review - Final launch approval\n\nProduct: $ARGUMENTS\nLaunch plan: [Step 2 plan]")
```
→ Receive GO/NO-GO decision

### Step 4: Deploy (GO only)
```
Read /agents/platform-integration-specialist.md
Task(prompt="You are the Platform Integration Specialist. [include definition]\n\nTask: Deploy execution\n\nProduct: $ARGUMENTS\nLaunch plan: [Step 2 plan]")
```
→ Receive deployment completion report

### Step 5: Catalog Update
```
Read /agents/delivery-manager.md
Task(prompt="You are the Delivery Manager. [include definition]\n\nTask: Product catalog update\n\nProduct: $ARGUMENTS\nDeploy result: [Step 4 result]")
```
→ Catalog update complete

## Completion Criteria
- Gate 5 GO decision
- Deployment complete
- Catalog updated
- `/products/catalog.md` has been updated
