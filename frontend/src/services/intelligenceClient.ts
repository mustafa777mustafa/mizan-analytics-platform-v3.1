import { requestJson } from "@/services/authClient";

export interface GeographicMarketContext {
  country?: string | null;
  region?: string | null;
  city?: string | null;
  additional_markets?: string[];
  expansion_targets?: string[];
  explicit_source?: "customer_selection" | "project_context" | "approved_settings";
}

export interface MarketNewsItem {
  item_id: string;
  headline: string;
  source: string;
  publication_date: string | null;
  event_date: string | null;
  original_url: string;
  geographic_market: string;
  related_industry: string;
  summary: string;
  potential_business_impact: string;
  impact_direction: "positive" | "negative" | "mixed" | "uncertain";
  relevance_score: number;
  confidence: "high" | "medium" | "low";
  claim_type: string;
}

export interface MarketIntelligenceReport {
  report_id: string;
  project_id: string;
  needs_geographic_input: boolean;
  missing_input_prompt: string | null;
  industry: string;
  geography: GeographicMarketContext;
  freshness_days: number;
  executive_summary: string;
  items: MarketNewsItem[];
  opportunities: string[];
  potential_risks: string[];
  conflicting_reports: string[];
  recommended_investigations: string[];
  explicit_uncertainty: string | null;
  generated_at: string;
}

export interface EvidenceReference {
  ref_type: "dataset" | "analysis" | "kpi" | "news" | "geography" | "business_memory";
  ref_id: string;
  label: string;
  url?: string | null;
  date?: string | null;
}

export interface BusinessRecommendationItem {
  recommendation_id: string;
  title: string;
  category: string;
  problem_or_opportunity: string;
  supporting_dataset_findings: string[];
  relevant_news: string[];
  geographic_relevance: string;
  expected_business_impact: string;
  suggested_actions: string[];
  priority: "high" | "medium" | "low";
  confidence: "high" | "medium" | "low";
  evidence_support_type: "customer_data" | "external_developments" | "both" | "hypothesis";
  limitations_and_assumptions: string[];
  evidence_refs: EvidenceReference[];
  status: "pending" | "approved" | "rejected" | "saved_to_memory" | "task_created";
}

export interface RecommendationsResponse {
  project_id: string;
  dataset_id: string;
  geography: GeographicMarketContext;
  recommendations: BusinessRecommendationItem[];
  insufficient_evidence_notes: string[];
  guardrail_check: Record<string, unknown>;
}

export interface BiAssistantResponse {
  allowed: boolean;
  answer: string;
  facts_used: string[];
  interpretations: string[];
  missing_information: string[];
  evidence_refs: EvidenceReference[];
  guardrail_verdict: Record<string, unknown>;
}

export function runMarketIntelligence(
  payload: {
    project_id: string;
    dataset_id?: string | null;
    business_sector?: string;
    industry?: string;
    business_activity?: string;
    geography: GeographicMarketContext;
    keywords?: string[];
    freshness_days?: number;
  },
  csrfToken: string,
): Promise<MarketIntelligenceReport> {
  return requestJson<MarketIntelligenceReport>("/api/v1/intelligence/market-research", {
    method: "POST",
    csrfToken,
    body: JSON.stringify(payload),
  });
}

export function generateEvidenceRecommendations(
  payload: {
    project_id: string;
    dataset_id: string;
    geography: GeographicMarketContext;
    market_report?: MarketIntelligenceReport | null;
  },
  csrfToken: string,
): Promise<RecommendationsResponse> {
  return requestJson<RecommendationsResponse>("/api/v1/intelligence/recommendations", {
    method: "POST",
    csrfToken,
    body: JSON.stringify(payload),
  });
}

export function queryBiAssistant(
  payload: {
    project_id: string;
    dataset_id?: string | null;
    question: string;
    language: "ar" | "en";
    geography: GeographicMarketContext;
    market_report?: MarketIntelligenceReport | null;
    recommendations?: BusinessRecommendationItem[];
  },
  csrfToken: string,
): Promise<BiAssistantResponse> {
  return requestJson<BiAssistantResponse>("/api/v1/intelligence/assistant", {
    method: "POST",
    csrfToken,
    body: JSON.stringify(payload),
  });
}
