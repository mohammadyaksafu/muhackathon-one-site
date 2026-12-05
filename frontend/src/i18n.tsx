import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

/* English is the source language: every UI string is its own key. t("Approve") returns the
   Bangla text when the user picked বাংলা and a translation exists, otherwise the English.
   Text computed by the backend (evidence, reasons, model output) stays as the platform wrote it. */
export type Lang = "en" | "bn";

const BN: Record<string, string> = {
  // ---- live lab ----
  "Live Lab": "লাইভ ল্যাব", "Break a real mesh from Git · the agent fixes it": "গিট থেকে আসল মেশ ভাঙুন · এজেন্ট ঠিক করবে",
  "A real Envoy sidecar, real traffic and a real GitHub repo: break it from your terminal, watch the agent fix it":
    "আসল Envoy সাইডকার, আসল ট্রাফিক আর আসল GitHub রিপো: টার্মিনাল থেকে ভাঙুন, এজেন্টকে ঠিক করতে দেখুন",
  "Live traffic: payments-api → ledger-service": "লাইভ ট্রাফিক: payments-api → ledger-service",
  "lab off": "ল্যাব বন্ধ", "FAILING": "ব্যর্থ হচ্ছে", "healthy": "সুস্থ", "5xx rate (15 s)": "5xx হার (১৫ সে.)",
  "requests / s": "রিকোয়েস্ট / সে.", "GitOps: Git is the source of truth": "GitOps: গিটই সত্যের উৎস",
  "repo": "রিপো", "token": "টোকেন", "set": "আছে", "missing": "নেই", "not configured": "কনফিগার করা হয়নি",
  "synced commit": "সিঙ্ক হওয়া কমিট", "last check": "শেষ চেক", "ago": "আগে",
  "Break it from your terminal": "টার্মিনাল থেকে ভাঙুন", "Copied": "কপি হয়েছে",
  "the sync applies your commit to Envoy in ~10 s → 503 UO (pool overflow)": "সিঙ্ক ~১০ সেকেন্ডে আপনার কমিট Envoy-তে বসায় → 503 UO (পুল ওভারফ্লো)",
  "the detector sees the error budget burn and opens INC-LAB-n": "ডিটেক্টর এরর বাজেট পুড়তে দেখে INC-LAB-n খোলে",
  "the agent investigates the live data and finds your commit": "এজেন্ট লাইভ ডেটা তদন্ত করে আপনার কমিট খুঁজে পায়",
  "a revert PR is opened and merged (after your approval, or alone at L3 for a bot)": "রিভার্ট PR খোলা ও মার্জ হয় (আপনার অনুমোদনে, অথবা বট হলে L3-তে নিজেই)",
  "the error rate is measured again: verified and closed": "এরর হার আবার মাপা হয়: যাচাই করে বন্ধ",
  "Lab incident": "ল্যাব ইনসিডেন্ট", "No lab incident yet. Run the break command and watch this card.": "এখনো কোনো ল্যাব ইনসিডেন্ট নেই। break কমান্ড চালান আর এই কার্ড দেখুন।",
  "Cause found on live data": "লাইভ ডেটায় পাওয়া কারণ", "commit": "কমিট", "by": "করেছেন", "not attributed": "কারণ নির্ধারিত হয়নি",
  "Plan": "পরিকল্পনা", "merged": "মার্জ হয়েছে", "Verified on live traffic": "লাইভ ট্রাফিকে যাচাই", "on": "—",
  "Approve: open & merge the revert PR": "অনুমোদন: রিভার্ট PR খুলুন ও মার্জ করুন",
  "What the agent did (live data)": "এজেন্ট যা করেছে (লাইভ ডেটা)", "Earlier lab incidents": "আগের ল্যাব ইনসিডেন্ট",
  // ---- shell / navigation ----
  "Operate": "পরিচালনা", "AI": "এআই", "Platform": "প্ল্যাটফর্ম", "Console": "কনসোল",
  "Dashboard": "ড্যাশবোর্ড", "Incidents": "ইনসিডেন্ট", "Demo Simulator": "ডেমো সিমুলেটর", "Log Analyzer": "লগ বিশ্লেষক",
  "Bounded Agent": "সীমাবদ্ধ এজেন্ট", "Analysis": "বিশ্লেষণ", "Collect": "সংগ্রহ",
  "Fleet health at a glance": "এক নজরে পুরো সিস্টেমের অবস্থা",
  "Observe → Attribute → Decide → Remediate → Verify": "পর্যবেক্ষণ → কারণ নির্ণয় → সিদ্ধান্ত → সমাধান → যাচাই",
  "Watch the whole workflow play out": "পুরো ওয়ার্কফ্লো চোখের সামনে চলতে দেখুন",
  "Upload real logs · find the problem · check the goal": "আসল লগ আপলোড · সমস্যা খুঁজুন · লক্ষ্য যাচাই",
  "R15/R16 · tools under guardrails": "R15/R16 · গার্ডরেইলের অধীনে টুল",
  "R8–R14 · advanced scenarios I–Q": "R8–R14 · উন্নত সিনারিও I–Q",
  "R7 · OpenTelemetry Collector": "R7 · OpenTelemetry Collector",
  "R17 worker & outbox · live adapters · R13 own traces · Git mirror": "R17 ওয়ার্কার ও আউটবক্স · লাইভ অ্যাডাপ্টার · R13 নিজস্ব ট্রেস · Git মিরর",
  "Ask CHA-BAGAN": "CHA-BAGAN-কে জিজ্ঞেস করুন", "Ask AI": "এআই-কে জিজ্ঞেস করুন", "Open assistant": "সহকারী খুলুন",
  "Ask the AI why an incident happened, what was ruled out, and what's safe to do.":
    "এআই-কে জিজ্ঞেস করুন ইনসিডেন্ট কেন হলো, কী বাদ দেওয়া হলো, আর কী করা নিরাপদ।",
  "Sign out": "সাইন আউট", "Signed out": "সাইন আউট হয়েছে", "live": "লাইভ", "open": "খোলা",
  "awaiting approval": "অনুমোদনের অপেক্ষায়", "API docs (Swagger): try every endpoint": "API ডকস (Swagger): প্রতিটি এন্ডপয়েন্ট চালিয়ে দেখুন",
  "Language": "ভাষা",

  // ---- login ----
  "Username": "ইউজারনেম", "Password": "পাসওয়ার্ড", "Sign in": "সাইন ইন", "Signing in…": "সাইন ইন হচ্ছে…",
  "Demo accounts · click to fill": "ডেমো অ্যাকাউন্ট · ক্লিক করলে পূরণ হবে",
  "Agentic AI Incident Commander · Service Mesh": "এজেন্টিক এআই ইনসিডেন্ট কমান্ডার · সার্ভিস মেশ",
  "8-stage workflow": "৮ ধাপের ওয়ার্কফ্লো", "LLM reasoning": "LLM যুক্তি", "guardrails in code": "কোডে গার্ডরেইল",
  "Welcome back": "আবার স্বাগতম", "Sign in to the operations console": "অপারেশন কনসোলে সাইন ইন করুন",

  // ---- statuses / stages ----
  "DETECTED": "শনাক্ত", "ATTRIBUTING": "কারণ খোঁজা হচ্ছে", "ATTRIBUTED": "কারণ পাওয়া গেছে", "NEEDS_REVIEW": "পর্যালোচনা দরকার",
  "PLANNING": "পরিকল্পনা", "AWAITING_APPROVAL": "অনুমোদনের অপেক্ষায়", "EXECUTING": "চলছে", "VERIFYING": "যাচাই হচ্ছে",
  "RESOLVED": "সমাধান হয়েছে", "ESCALATED": "মানুষের কাছে পাঠানো হয়েছে", "CLOSED": "বন্ধ",
  "Observe": "পর্যবেক্ষণ", "Correlate": "সম্পর্ক", "Attribute": "কারণ", "Decide": "সিদ্ধান্ত",
  "Remediate": "সমাধান", "Verify": "যাচাই", "Learn": "শেখা", "Review": "পর্যালোচনা", "Approve": "অনুমোদন",
  "Resolved": "সমাধান", "Escalated": "এসকেলেটেড",

  // ---- common buttons ----
  "Reject": "প্রত্যাখ্যান", "Execute": "কার্যকর করুন", "Close": "বন্ধ করুন", "Cancel": "বাতিল", "Reset": "রিসেট",
  "Run": "চালান", "Pause": "বিরতি", "Resume": "আবার শুরু", "Reopen": "আবার খুলুন", "Take over": "নিজে দায়িত্ব নিন",
  "Edit plan": "পরিকল্পনা সম্পাদনা", "Save edit": "সম্পাদনা সংরক্ষণ", "Verify recovery": "পুনরুদ্ধার যাচাই",
  "Compensate (undo the fix)": "ক্ষতিপূরণ (সমাধান ফিরিয়ে নিন)", "Explain": "ব্যাখ্যা করুন", "Good call": "সঠিক সিদ্ধান্ত",
  "Bad call": "ভুল সিদ্ধান্ত", "Open incident": "ইনসিডেন্ট খুলুন", "Seed a scenario": "সিনারিও যোগ করুন", "Step": "ধাপ",
  "clear": "মুছুন", "Clear": "মুছুন", "view all →": "সব দেখুন →", "Run demo simulator": "ডেমো সিমুলেটর চালান",
  "speed": "গতি", "running": "চলছে",
  "Select an incident to inspect the full evidence chain": "পুরো প্রমাণ-শৃঙ্খল দেখতে একটি ইনসিডেন্ট বেছে নিন",
  "read-only role: actions disabled": "শুধু-পড়ার ভূমিকা: কাজ বন্ধ", "no human checkpoint pending": "কোনো মানব-অনুমোদন বাকি নেই",
  "evidence chain": "প্রমাণ-শৃঙ্খল", "safety chain": "নিরাপত্তা-শৃঙ্খল", "proposed action": "প্রস্তাবিত পদক্ষেপ",
  "missing evidence": "অনুপস্থিত প্রমাণ", "ruled out": "বাদ দেওয়া হয়েছে", "severity": "তীব্রতা", "status": "অবস্থা",
  "cause": "কারণ", "action": "পদক্ষেপ", "escalations": "এসকেলেশন", "affected routes": "প্রভাবিত রুট",
  "affected services": "প্রভাবিত সার্ভিস", "user-visible": "ব্যবহারকারী যা দেখে", "users actually see": "ব্যবহারকারী আসলে যা দেখে",
  "dashboard says": "ড্যাশবোর্ড বলে", "dashboard (raw)": "ড্যাশবোর্ড (কাঁচা)", "declined · insufficient evidence": "প্রত্যাখ্যাত · প্রমাণ যথেষ্ট নয়",
  "honestly declined": "সৎভাবে প্রত্যাখ্যাত", "attributed": "কারণ নির্ণীত", "declined": "প্রত্যাখ্যাত",

  // ---- dashboard / KPI ----
  "Operations dashboard": "অপারেশন ড্যাশবোর্ড", "open incidents": "খোলা ইনসিডেন্ট", "SEV-1 active": "সক্রিয় SEV-1",
  "resolved & verified": "সমাধান ও যাচাই সম্পন্ন", "awaiting human approval": "মানুষের অনুমোদনের অপেক্ষায়",
  "Recent incidents": "সাম্প্রতিক ইনসিডেন্ট", "Severity mix": "তীব্রতার বণ্টন", "Incident workflow": "ইনসিডেন্ট ওয়ার্কফ্লো",
  "Error-budget burn by open incident": "খোলা ইনসিডেন্ট অনুযায়ী এরর-বাজেট খরচ", "Platform health": "প্ল্যাটফর্মের স্বাস্থ্য",
  "Calibration (R14)": "ক্যালিব্রেশন (R14)", "AI Reasoning": "এআই যুক্তি", "AI reasoning": "এআই যুক্তি",
  "how far each incident has progressed through the eight-stage pipeline": "আট ধাপের পাইপলাইনে প্রতিটি ইনসিডেন্ট কতদূর এগিয়েছে",
  "how trustworthy the attributions are": "কারণ নির্ণয় কতটা নির্ভরযোগ্য", "click a row to open the evidence chain": "প্রমাণ দেখতে একটি সারিতে ক্লিক করুন",
  "user-visible burn rate · line = 14.4× page threshold": "ব্যবহারকারী-দৃশ্যমান burn rate · রেখা = 14.4× পেজ সীমা",
  "burn rate": "burn rate (বাজেট খরচের হার)", "Burn rate": "Burn rate (বাজেট খরচের হার)", "Error budget": "এরর বাজেট",
  "Budget consumed": "বাজেট খরচ হয়েছে", "Budget lasts": "বাজেট টিকবে", "SLO target": "SLO লক্ষ্য",
  "SLI (user-visible)": "SLI (ব্যবহারকারী-দৃশ্যমান)", "user-visible error rate": "ব্যবহারকারী-দৃশ্যমান এরর রেট",
  "dashboard error rate": "ড্যাশবোর্ডের এরর রেট", "all requests": "সব রিকোয়েস্ট", "requests": "রিকোয়েস্ট",
  "objective from config": "কনফিগ থেকে লক্ষ্য", "30 days ÷ burn": "৩০ দিন ÷ burn", "burn ≥ 14.4× page threshold": "burn ≥ 14.4× হলে পেজ",
  "edge SLI after exclusions": "বাদ দেওয়ার পরে এজ SLI", "safety chain held the action": "নিরাপত্তা-শৃঙ্খল পদক্ষেপ আটকে রেখেছে",
  "Agent kill switch": "এজেন্ট কিল সুইচ", "OTel Collector": "OTel Collector",
  "Kolapata Pay · payments mesh — honest SLIs, evidence-backed attribution, guarded remediation":
    "Kolapata Pay · পেমেন্ট মেশ — সৎ SLI, প্রমাণভিত্তিক কারণ নির্ণয়, সুরক্ষিত সমাধান",

  // ---- incidents ----
  "all incidents": "সব ইনসিডেন্ট", "Audit trail": "অডিট ট্রেইল", "every transition, actor and reason — append-only": "প্রতিটি পরিবর্তন, কে করেছে ও কারণ — শুধু যোগ হয়, মোছা যায় না",
  "R1 · Honest indicator": "R1 · সৎ নির্দেশক", "R3 · Blast radius & severity": "R3 · প্রভাবের পরিধি ও তীব্রতা",
  "R4 · Plan & safety chain": "R4 · পরিকল্পনা ও নিরাপত্তা-শৃঙ্খল", "R5 / R11 · Remediation applied": "R5 / R11 · প্রয়োগকৃত সমাধান",
  "R10 · Attribute (mechanism, not recency)": "R10 · কারণ নির্ণয় (মেকানিজম দিয়ে, সময় দিয়ে নয়)", "R9 · Correlate": "R9 · সম্পর্ক নির্ণয়",
  "R11 · Remediate (Git Saga)": "R11 · সমাধান (Git Saga)", "R12 · Verify (cause + symptom)": "R12 · যাচাই (কারণ + লক্ষণ)",
  "R13 · Meta / self-observability": "R13 · নিজের পর্যবেক্ষণ", "R14 · Learn / calibration": "R14 · শেখা / ক্যালিব্রেশন",
  "Human control (R15) · failure drill (R6)": "মানব নিয়ন্ত্রণ (R15) · ব্যর্থতা মহড়া (R6)",
  "approvals time out to a human, never to auto-approve · take over at any step · reopen keeps the original closure":
    "অনুমোদনের সময় শেষ হলে মানুষের কাছে যায়, নিজে থেকে অনুমোদন হয় না · যেকোনো ধাপে দায়িত্ব নিন · আবার খুললেও আগের বন্ধের রেকর্ড থাকে",
  "AI at work — models propose, rules verify, humans decide": "এআই কাজ করছে — মডেল প্রস্তাব দেয়, নিয়ম যাচাই করে, মানুষ সিদ্ধান্ত নেয়",
  "LLM narrative over the computed evidence — guardrails enforced in code": "হিসাব করা প্রমাণের উপর LLM-এর ব্যাখ্যা — গার্ডরেইল কোডে প্রয়োগ করা",
  "Scores & decision trace": "স্কোর ও সিদ্ধান্তের ধারা", "Recommended next steps": "পরবর্তী করণীয়",
  "Learning from humans (reinforcement learning)": "মানুষের কাছ থেকে শেখা (রিইনফোর্সমেন্ট লার্নিং)",
  "Teach the platform: this is the real cause": "প্ল্যাটফর্মকে শেখান: আসল কারণ এটা",
  "Agent recommendation": "এজেন্টের সুপারিশ", "Run agent on this incident": "এই ইনসিডেন্টে এজেন্ট চালান",
  "R15 · the agent proposes; a human approves through the normal path": "R15 · এজেন্ট প্রস্তাব দেয়; মানুষ স্বাভাবিক পথে অনুমোদন দেয়",
  "The agent has not run on this incident yet.": "এই ইনসিডেন্টে এজেন্ট এখনও চলেনি।",
  "Search incidents…": "ইনসিডেন্ট খুঁজুন…", "reset all": "সব রিসেট", "reset demo": "ডেমো রিসেট", "the full incident": "পুরো ইনসিডেন্ট", "AI reasoning, honest indicator, evidence chain, safety chain, actions and audit trail, computed from the live data": "লাইভ ডেটা থেকে হিসাব করা AI-এর যুক্তি, সৎ সূচক, প্রমাণ, সেফটি চেইন, অ্যাকশন ও অডিট ট্রেইল", "Break it: from here or your terminal": "ভাঙুন: এখান থেকে বা টার্মিনাল থেকে", "Set maxConnections in the repo": "রিপোতে maxConnections ঠিক করুন", "now": "এখন", "commit as a bot (ci-bot-chaos)": "বট হিসেবে কমিট (ci-bot-chaos)", "A bot change: at autonomy L3 the agent reverts it alone.": "বটের পরিবর্তন: L3 অটোনমিতে এজেন্ট নিজেই রিভার্ট করে।", "Committed as you: the agent finds it and asks you to approve the revert.": "আপনার নামে কমিট: এজেন্ট এটি খুঁজে পেয়ে রিভার্টের অনুমোদন চাইবে।", "Restore 200 (manual fix)": "২০০ ফিরিয়ে দিন (হাতে ঠিক করা)", "set L3": "L3 করুন", "back to L1": "L1-এ ফিরুন", "Pushed": "পুশ হয়েছে", "Autonomy": "অটোনমি", "Demo board re-seeded": "ডেমো বোর্ড আবার সাজানো হয়েছে", "New incident per replay": "প্রতি রিপ্লেতে নতুন ইনসিডেন্ট", "awaiting": "অপেক্ষমাণ", "resolved": "সমাধান হয়েছে",
  "Watch it live": "লাইভ দেখুন", "Approve the agent's proposal": "এজেন্টের প্রস্তাব অনুমোদন করুন",

  // ---- agent page ----
  "Bounded agent": "সীমাবদ্ধ এজেন্ট",
  "R15 / R16 · observe → plan → act via typed tools, under guardrails enforced in code":
    "R15 / R16 · পর্যবেক্ষণ → পরিকল্পনা → টাইপড টুল দিয়ে কাজ, কোডে প্রয়োগ করা গার্ডরেইলের অধীনে",
  "Autonomy, budgets & kill switch": "স্বায়ত্তশাসন, বাজেট ও কিল সুইচ",
  "the operator sets the level; the model can never raise it": "লেভেল অপারেটর ঠিক করেন; মডেল কখনো বাড়াতে পারে না",
  "Run the agent on a scenario": "একটি সিনারিওতে এজেন্ট চালান",
  "each step is a typed tool call checked by INPUT / OUTPUT / POLICY / BUDGET guardrails":
    "প্রতিটি ধাপ একটি টাইপড টুল কল, INPUT / OUTPUT / POLICY / BUDGET গার্ডরেইল দিয়ে যাচাই করা",
  "Stored trajectories": "সংরক্ষিত ট্র্যাজেক্টরি", "every run is kept in the shared store and can be replayed": "প্রতিটি রান শেয়ার্ড স্টোরে থাকে এবং আবার চালানো যায়",
  "Live agent run": "লাইভ এজেন্ট রান", "Start live run": "লাইভ রান শুরু", "Stop (kill switch)": "থামান (কিল সুইচ)",
  "Who chooses the tools": "টুল কে বেছে নেয়", "LLM (the model decides)": "LLM (মডেল সিদ্ধান্ত নেয়)", "Rules (deterministic)": "নিয়ম (নির্ধারিত)",
  "Auto": "স্বয়ংক্রিয়", "Scenario": "সিনারিও", "Pace": "গতি", "fast": "দ্রুত", "normal": "স্বাভাবিক", "slow": "ধীর",
  "One-click demos": "এক-ক্লিক ডেমো", "steps": "ধাপ", "tool calls": "টুল কল", "tokens": "টোকেন", "planner": "পরিকল্পক",
  "thinking…": "ভাবছে…", "waiting for the first step…": "প্রথম ধাপের অপেক্ষায়…", "refused": "প্রত্যাখ্যাত", "ok": "ঠিক আছে",
  "why": "কেন", "result": "ফলাফল", "guards": "গার্ড", "Final outcome": "চূড়ান্ত ফলাফল", "Open the incident": "ইনসিডেন্ট খুলুন",
  "Approve & execute": "অনুমোদন ও কার্যকর", "Replay & compare guard decisions": "আবার চালিয়ে গার্ডের সিদ্ধান্ত মিলিয়ে দেখুন",
  "from start": "শুরু থেকে", "next step": "পরের ধাপ", "all": "সব", "level": "লেভেল", "observe": "শুধু পর্যবেক্ষণ",
  "suggest": "শুধু পরামর্শ", "act with approval": "অনুমোদন নিয়ে কাজ", "act within guardrails": "গার্ডরেইলের মধ্যে কাজ",
  "max steps": "সর্বোচ্চ ধাপ", "max tool calls": "সর্বোচ্চ টুল কল", "loop limit": "লুপ সীমা", "autonomy": "স্বায়ত্তশাসন",
  "token budget": "টোকেন বাজেট", "actions / hour": "পদক্ষেপ / ঘণ্টা",
  "Kill switch: OFF": "কিল সুইচ: বন্ধ", "● KILL SWITCH ON — drop to L0": "● কিল সুইচ চালু — L0-এ নেমে গেছে",
  "agent held at L0 (observe only)": "এজেন্ট L0-এ আটকে আছে (শুধু পর্যবেক্ষণ)",
  "checked before every tool call — flipping it during a run stops the running agent": "প্রতিটি টুল কলের আগে দেখা হয় — রান চলার সময় চালু করলে এজেন্ট থেমে যায়",
  "Quick run (whole trajectory at once)": "দ্রুত রান (পুরো ট্র্যাজেক্টরি একসাথে)",
  "Prompt injection (R16 INPUT)": "প্রম্পট ইনজেকশন (R16 INPUT)", "Faulty model (R16 OUTPUT/BUDGET)": "ত্রুটিপূর্ণ মডেল (R16 OUTPUT/BUDGET)",
  "The model is choosing each tool; the code checks every call.": "মডেল প্রতিটি টুল বেছে নিচ্ছে; কোড প্রতিটি কল যাচাই করছে।",
  "LLM unavailable — running with the rules planner": "LLM পাওয়া যাচ্ছে না — নিয়ম-ভিত্তিক পরিকল্পক চলছে",
  "switched to rules": "নিয়মে বদলানো হয়েছে",
  "Approved — the worker is executing it": "অনুমোদিত — ওয়ার্কার কার্যকর করছে",
  "awaiting_approval": "অনুমোদনের অপেক্ষায়", "escalated": "মানুষের কাছে পাঠানো", "killed": "থামানো হয়েছে",
  "executed_L3": "L3-এ কার্যকর", "held_L2": "L2-এ আটকানো", "held": "আটকানো", "interrupted": "বাধাপ্রাপ্ত", "pending": "চলছে",
  "Happy path: investigate → propose → you approve": "সাধারণ পথ: তদন্ত → প্রস্তাব → আপনি অনুমোদন দিন",
  "Controller conflict: agent escalates instead of acting": "কন্ট্রোলার সংঘাত: এজেন্ট কাজ না করে মানুষের কাছে পাঠায়",
  "Prompt injection in a log is flagged, never followed": "লগে থাকা প্রম্পট ইনজেকশন ধরা পড়ে, মানা হয় না",
  "Bad model output is rejected by named guardrails": "খারাপ মডেল আউটপুট নির্দিষ্ট গার্ডরেইলে বাতিল হয়",
  "Slow run — press Stop to kill it mid-run": "ধীর রান — মাঝপথে থামাতে Stop চাপুন",
  "L3: dry run first, then act within the hourly budget": "L3: আগে ড্রাই রান, তারপর ঘণ্টার বাজেটের মধ্যে কাজ",

  // ---- other pages (titles) ----
  "Demo simulator": "ডেমো সিমুলেটর", "Advanced analysis": "উন্নত বিশ্লেষণ", "Collector pipeline": "Collector পাইপলাইন",
  "Configuration, live (R1 · R15)": "লাইভ কনফিগারেশন (R1 · R15)", "Resilience (14C · R13)": "স্থিতিস্থাপকতা (14C · R13)",
  "Worker & transactional outbox (R17)": "ওয়ার্কার ও ট্রানজ্যাকশনাল আউটবক্স (R17)", "Swap adapters live": "লাইভ অ্যাডাপ্টার বদলান",
  "The platform's own traces (R13)": "প্ল্যাটফর্মের নিজস্ব ট্রেস (R13)", "Own metrics (this instance)": "নিজস্ব মেট্রিক (এই ইনস্ট্যান্স)",
  "Git mirror of infra/mesh (R11)": "infra/mesh-এর Git মিরর (R11)", "Inject a Collector fault": "Collector-এ ত্রুটি ঢোকান",
  "Replay an advanced scenario through the Collector": "Collector দিয়ে উন্নত সিনারিও আবার চালান",
  "Where the errors are": "এরর কোথায়", "Top error signatures": "প্রধান এরর স্বাক্ষর", "Error timeline": "এররের সময়রেখা",
  "Detected failure mechanisms": "শনাক্ত ব্যর্থতার মেকানিজম", "Try a real-world sample": "বাস্তব নমুনা চালিয়ে দেখুন",
  "Log lines": "লগ লাইন", "lines parsed": "লাইন পড়া হয়েছে", "AI interpretation": "এআই ব্যাখ্যা",
  "Upload real logs — CHA-BAGAN finds the problem, checks the reliability goal and explains it":
    "আসল লগ আপলোড করুন — CHA-BAGAN সমস্যা খুঁজে বের করে, নির্ভরযোগ্যতার লক্ষ্য যাচাই করে এবং ব্যাখ্যা দেয়",
  "Pick a scenario and watch the platform run the full Collect → Learn workflow against the live backend":
    "একটি সিনারিও বেছে নিন এবং দেখুন প্ল্যাটফর্ম লাইভ ব্যাকএন্ডে পুরো সংগ্রহ → শেখা ওয়ার্কফ্লো চালায়",
  "R7 · ingest metrics, traces and logs through a real OpenTelemetry Collector": "R7 · আসল OpenTelemetry Collector দিয়ে মেট্রিক, ট্রেস ও লগ গ্রহণ",
  "R8 Observe · R9 Correlate · R10 Attribute · R11 Remediate · R12 Verify · R13 Meta · R14 Learn":
    "R8 পর্যবেক্ষণ · R9 সম্পর্ক · R10 কারণ · R11 সমাধান · R12 যাচাই · R13 মেটা · R14 শেখা",
  "R17 worker & outbox · swap-live adapters · R13 the platform's own traces and metrics · R11 Git mirror":
    "R17 ওয়ার্কার ও আউটবক্স · লাইভ অ্যাডাপ্টার বদল · R13 প্ল্যাটফর্মের নিজস্ব ট্রেস ও মেট্রিক · R11 Git মিরর",
  "the API records the intent; a separate worker applies it": "API উদ্দেশ্য লিখে রাখে; আলাদা একটি ওয়ার্কার তা প্রয়োগ করে",
  "two independent query paths with automatic failover · fail closed on actions · labelled degraded modes":
    "দুটি স্বাধীন কোয়েরি পথ, স্বয়ংক্রিয় ফেইলওভার · সমস্যায় পদক্ষেপ বন্ধ · দুর্বল অবস্থা চিহ্নিত",
  "config, not constants: change it here and every API instance recomputes from the same stored data — no restart, no re-ingest":
    "ধ্রুবক নয়, কনফিগ: এখানে বদলালে প্রতিটি API ইনস্ট্যান্স একই সংরক্ষিত ডেটা থেকে আবার হিসাব করে — রিস্টার্ট লাগে না",
};

const LangCtx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (s: string) => string }>({
  lang: "en", setLang: () => {}, t: (s) => s,
});

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("cha_lang") === "bn" ? "bn" : "en"));
  const setLang = (l: Lang) => { localStorage.setItem("cha_lang", l); setLangState(l); };
  useEffect(() => { document.documentElement.lang = lang === "bn" ? "bn" : "en"; }, [lang]);
  const t = (s: string) => (lang === "bn" && s ? BN[s] ?? s : s);
  return <LangCtx.Provider value={{ lang, setLang, t }}>{children}</LangCtx.Provider>;
}

export const useLang = () => useContext(LangCtx);
export const useT = () => useContext(LangCtx).t;

export function LangToggle({ className = "" }: { className?: string }) {
  const { lang, setLang, t } = useLang();
  return (
    <div className={`flex items-center rounded-lg border border-line bg-ink-850/70 p-0.5 text-xs ${className}`} title={t("Language")} role="group" aria-label="Language">
      {(["en", "bn"] as Lang[]).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l}
          className={`rounded-md px-2 py-1 font-semibold transition ${lang === l ? "bg-accent/25 text-white" : "text-slate-400 hover:text-white"}`}>
          {l === "en" ? "EN" : "বাংলা"}
        </button>
      ))}
    </div>
  );
}
