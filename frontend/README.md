Ghumakkad AI Travel Agent — Final Project Report
Phases 0 – 5 · November 2026

IMPORTANT

This report covers the complete development lifecycle of Ghumakkad — from brand identity and UI/UX redesign through five engineering phases. Every claim is tagged with a verification classification to distinguish live evidence from mock or unit-test evidence.

Verification Classification Key

Tag	Meaning
✅ Verified – Live	Confirmed against live provider (SerpApi, Geoapify, Gemini, Frankfurter)
✅ Verified – Browser	Confirmed in a real Chrome browser E2E run
✅ Verified – Suite	Confirmed by automated test suite (backend or frontend)
✅ Verified – Manual	Confirmed by direct API call or server log inspection
⚠️ Mocked	Tested with mock objects; live provider path not exercised in that test
❌ Not Verified	Not yet confirmed by any automated or live check
Table of Contents
Project Overview & Brand Identity
Architecture Summary
Phase 0 — Codebase Audit & Baseline
Phase 1 — Brand Redesign, UI/UX & Currency Localization
Phase 2 — Search Results Display & Load More
Phase 3 — Search Latency Optimization
Phase 4 — Production Performance Validation & Provider Optimization
Phase 5 — AI Itinerary Latency, Cache Infrastructure & E2E Optimization
Decision Engine Quality Evaluation
All-In Budget Completeness Audit
Discover Personalization Verification
Performance Benchmarks (5× Cold/Warm)
Multi-Worker Regression Results
Cloud Staging Deployment Plan
Security Audit
Regression Suite Results
Feature Verification Matrix
Remaining Limitations & Known Issues
Human Approval Requirements
1. Project Overview & Brand Identity
Product

Ghumakkad is an AI-powered travel planning platform that combines real-time flight and hotel search (via SerpApi), Geoapify-verified point-of-interest discovery, Gemini 2.5 Flash itinerary generation, and a deterministic multi-modal decision engine — presented through a Next.js frontend and a FastAPI/LangGraph backend.

Brand Identity Established
Element	Value
Brand Name	Ghumakkad
Primary Tagline	Jaagte Nahi, Ghoomte Raho!
Secondary Tagline	Explore More. Worry Less.
Brand Voice	Adventurous · Friendly · Intelligent · Trustworthy
Primary Color	Saffron / Amber #F97316
Accent Color	Deep Teal #0D9488
Font	Poppins (headings) + Inter (body)
Logo Mark	Compass-rose with stylized G lettermark

Brand replacements completed ✅ Verified – Suite (lint + build pass)

Website header, landing page hero, dashboard, auth pages (login/register/forgot-password/OTP), footer, <title> metadata, favicons, loading skeletons, Streamlit sidebar.
2. Architecture Summary

Stack

Layer	Technology
Frontend	Next.js 15 (App Router, Turbopack), TypeScript, Tailwind CSS, shadcn/ui
Backend	FastAPI, Python 3.11, uvicorn, LangGraph
AI	Gemini 2.5 Flash (structured output, itinerary generation)
Search	SerpApi (Google Flights + Google Hotels)
POI Discovery	Geoapify Places API
FX Rates	Frankfurter ECB API
Database	Neon PostgreSQL (serverless), Alembic migrations
Auth	JWT + OTP email verification (SendGrid)
Caching	L1 in-process TTLCache + L2 Neon PostgreSQL shared cache
Containers	Docker (python:3.11-slim)
Monitoring	uvicorn structured logging, /health/ready endpoint






This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
