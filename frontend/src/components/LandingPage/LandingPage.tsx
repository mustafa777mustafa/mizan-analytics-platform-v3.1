import {
  ArrowDown,
  BarChart3,
  Bot,
  CheckCircle2,
  Database,
  Globe2,
  Layers,
  Lock,
  Scale,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function LandingPage({
  onOpenAuth,
}: {
  onOpenAuth?: (mode: "login" | "register") => void;
}) {
  const { t, i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const pillars = [
    {
      icon: Database,
      tone: "positive" as const,
      titleAr: "حسابات حتمية دقيقة 100%",
      titleEn: "100% Deterministic Calculations",
      descAr:
        "كل الإحصاءات والارتباطات ومؤشرات الأداء KPIs تُحسب حتمياً عبر Pandas وNumPy داخل بيئة معزولة — الذكاء الاصطناعي يفسر فقط ولا يبتكر أرقاماً.",
      descEn:
        "Every statistic, correlation, and KPI is computed deterministically via Pandas & NumPy in an isolated sandbox — AI interprets verified metadata and never invents numbers.",
    },
    {
      icon: Workflow,
      tone: "neutral" as const,
      titleAr: "مسار عمل ذكي من 12 مرحلة",
      titleEn: "12-Stage Intelligent Workflow",
      descAr:
        "اختر بين التنفيذ التلقائي الكامل (FULL AUTO)، أو الإرشاد الذكي (AI-GUIDED)، أو التحكم اليدوي (MANUAL CONTROL) مع نقاط استعادة وEDA مدمج.",
      descEn:
        "Choose FULL AUTO, AI-GUIDED, or MANUAL CONTROL with persistent checkpoints, embedded Stage 4 EDA, and an evidence-backed AI Feature Advisor.",
    },
    {
      icon: BarChart3,
      tone: "warning" as const,
      titleAr: "محرر رسوم ولوحات وتقارير تنفيذية",
      titleEn: "Interactive Dashboards & 12-Section Reports",
      descAr:
        "محرر Plotly احترافي، إدارة إصدارات اللوحات مع الحفاظ على تعديلاتك، وتقارير تنفيذية قابلة للتعديل والتصدير بصيغ Markdown وHTML وJSON وCSV.",
      descEn:
        "Professional Plotly chart editor, versioned dashboards preserving your edits, and 12-section editable reports exportable to Markdown, HTML, JSON, and CSV.",
    },
    {
      icon: Globe2,
      tone: "neutral" as const,
      titleAr: "ذكاء السوق والموقع الجغرافي والتوصيات",
      titleEn: "Market Intelligence & Geo Recommendations",
      descAr:
        "يربط بياناتك بأخبار السوق الموثقة والسياق الجغرافي المستهدف لإنتاج توصيات مدعومة بالأدلة وذاكرة أعمال مؤسسية.",
      descEn:
        "Correlates your datasets with verified market news and explicit target geography for evidence-backed recommendations and Business Memory.",
    },
    {
      icon: ShieldCheck,
      tone: "positive" as const,
      titleAr: "حوكمة مركزية وعزل مؤسسي PG16 RLS",
      titleEn: "Centralized Guardrails & PG16 RLS",
      descAr:
        "عزل صارم للمستأجرين، حماية من حقن الأوامر، فحص رقمي ±5%، بوابات موافقة بشرية، وسجل تدقيق غير قابل للتعديل.",
      descEn:
        "PostgreSQL 16 Row-Level Security, prompt-injection defense, ±5% numeric grounding, human approval gates, and immutable audit logging.",
    },
  ];

  const highlights = [
    { value: "5", labelAr: "مراحل عمل ذكية مترابطة", labelEn: "Consolidated Workflow Stages" },
    { value: "10+", labelAr: "أنواع تصورات ولوحات تفاعلية", labelEn: "Interactive Chart Types" },
    { value: "±5%", labelAr: "حاجز التحقق الرقمي", labelEn: "Numeric Guardrail" },
    { value: "RLS", labelAr: "عزل قاعدة البيانات", labelEn: "PG16 Tenant Isolation" },
  ];

  const modes = [
    {
      title: "FULL AUTO",
      subAr: "تنفيذ تلقائي شامل للمالك",
      subEn: "End-to-End Autonomous Execution",
      descAr: "من رفع الملف وحتى التقرير واللوحة التنفيذية بضغطة واحدة.",
      descEn: "From dataset upload to executive dashboard and report in one run.",
    },
    {
      title: "AI-GUIDED",
      subAr: "إرشاد ذكي مع موافقتك",
      subEn: "Collaborative Advisor & Approval",
      descAr: "يقترح الوكيل التنظيف والمؤشرات والرسوم، وتعتمد أنت أو تعدّل.",
      descEn: "Agents propose cleaning, KPIs, and charts; you review and approve.",
    },
    {
      title: "MANUAL CONTROL",
      subAr: "تحكم هندسي خطوة بخطوة",
      subEn: "Step-by-Step Analyst Control",
      descAr: "تنفيذ وتخطي وإعادة ضبط كل مرحلة بشكل مستقل تماماً.",
      descEn: "Execute, skip, customize, or retry every stage independently.",
    },
  ];

  return (
    <div className="mx-auto max-w-[1440px] space-y-12 sm:space-y-16" data-testid="mizan-landing-page">
      {/* Hero: M3 large surface container, display type, filled + outlined actions */}
      <section className="md-enter relative overflow-hidden rounded-[var(--md-sys-shape-extra-large)] bg-[var(--md-sys-color-surface-container-low)] p-6 sm:p-10 lg:p-14">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -end-24 -top-24 h-72 w-72 rounded-full bg-[var(--md-sys-color-primary-container)] opacity-60 blur-3xl"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-32 start-1/3 h-64 w-64 rounded-full bg-[var(--md-sys-color-tertiary-container)] opacity-40 blur-3xl"
        />
        <div className="relative grid items-center gap-10 lg:grid-cols-12">
          <div className="min-w-0 space-y-6 lg:col-span-7">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="info">
                <Scale aria-hidden="true" />
                <span>{isAr ? "منصة ميزان للتحليل الذكي" : "Mizan Analytics Platform"}</span>
              </Badge>
              <Badge tone="neutral">
                <Sparkles aria-hidden="true" />
                <span>{isAr ? "عربي RTL / إنجليزي LTR" : "Bilingual AR / EN"}</span>
              </Badge>
            </div>

            <h1 className="md-headline-large sm:md-display-small lg:md-display-medium font-medium text-balance text-[var(--md-sys-color-on-surface)]">
              {t("hero.title")}
            </h1>

            <p className="md-body-large max-w-2xl text-[var(--md-sys-color-on-surface-variant)]">
              {isAr
                ? "ارفع ملف CSV أو Excel، فتحسب Pandas كل رقم داخل بيئة معزولة، ثم يفسّره فريق من خمسة وكلاء ذكاء اصطناعي. أي رقم لا يطابق الحساب يُرفض قبل أن يصل إلى تقريرك."
                : "Upload a CSV or Excel file. Pandas computes every number in an isolated sandbox, then a crew of five AI agents explains them. Any figure that does not match the calculation is rejected before it reaches your report."}
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button
                type="button"
                variant="filled"
                onClick={() => (onOpenAuth ? onOpenAuth("login") : scrollToSection("auth-portal"))}
                data-testid="landing-cta-start"
              >
                <span>{isAr ? "ابدأ الآن" : "Get Started"}</span>
                <ArrowDown aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="outlined"
                onClick={() => scrollToSection("platform-capabilities")}
                data-testid="landing-cta-explore"
              >
                <span>{isAr ? "كيف تعمل المنصة" : "How it works"}</span>
              </Button>
            </div>
          </div>

          {/* Identity metric grid */}
          <div className="grid min-w-0 grid-cols-2 gap-3 lg:col-span-5">
            {highlights.map((item) => (
              <div
                key={item.value}
                className="rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)] p-4 md-elevation-1"
              >
                <div className="md-headline-medium font-semibold text-[var(--md-sys-color-primary)] tabular-figures">
                  {item.value}
                </div>
                <div className="md-label-medium mt-1 text-[var(--md-sys-color-on-surface-variant)]">
                  {isAr ? item.labelAr : item.labelEn}
                </div>
              </div>
            ))}
            <div className="col-span-2 rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-secondary-container)] p-4 text-[var(--md-sys-color-on-secondary-container)]">
              <div className="md-title-small flex items-start gap-2">
                <Bot className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  {isAr
                    ? "المصادر المدعومة: CSV • Excel (.xlsx) • JSON • SQL • REST API"
                    : "Supported Sources: CSV • Excel (.xlsx) • JSON • SQL • REST API"}
                </span>
              </div>
              <p className="md-body-small mt-1 opacity-90">
                {isAr
                  ? "فحص تلقائي لسلامة الملفات، إصدارات بيانات غير قابلة للتعديل، وتتبع كامل لمصدر كل مؤشر."
                  : "Automatic archive integrity checks, immutable dataset versions, and end-to-end data lineage."}
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Core pillars */}
      <section id="platform-capabilities" className="scroll-mt-20 space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <h2 className="md-headline-small text-[var(--md-sys-color-on-surface)]">
              {isAr ? "لماذا ميزان للتحليل؟" : "Why Mizan Analytics?"}
            </h2>
            <p className="md-body-medium text-[var(--md-sys-color-on-surface-variant)]">
              {isAr
                ? "مبنية على فصل واضح بين الحسابات الحتمية، وتفسير الذكاء الاصطناعي، واعتماد الإنسان."
                : "Built on a strict separation between deterministic math, AI interpretation, and human approval."}
            </p>
          </div>
          <Badge tone="neutral">
            <Layers aria-hidden="true" />
            <span>{isAr ? "معمارية موثقة ومختبرة" : "Verified Architecture"}</span>
          </Badge>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {pillars.map((pillar) => {
            const Icon = pillar.icon;
            return (
              <Card key={pillar.titleEn} variant="filled" className="flex flex-col gap-3 p-5">
                <CardHeader className="p-0">
                  <div className="mb-4 flex items-center justify-between">
                    <span className="inline-flex h-12 w-12 items-center justify-center rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-primary-container)] text-[var(--md-sys-color-on-primary-container)]">
                      <Icon className="h-6 w-6" aria-hidden="true" />
                    </span>
                    <Badge tone={pillar.tone}>
                      <CheckCircle2 aria-hidden="true" />
                    </Badge>
                  </div>
                  <CardTitle>{isAr ? pillar.titleAr : pillar.titleEn}</CardTitle>
                </CardHeader>
                <CardContent className="md-body-medium p-0 text-[var(--md-sys-color-on-surface-variant)]">
                  {isAr ? pillar.descAr : pillar.descEn}
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>

      {/* Three execution modes */}
      <section className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="md-headline-small text-[var(--md-sys-color-on-surface)]">
            {isAr ? "ثلاثة أوضاع تشغيل تناسب فريقك" : "Three Execution Modes Tailored to Your Team"}
          </h2>
          <Badge tone="neutral">
            <Lock aria-hidden="true" />
            <span>{isAr ? "تبديل مرن في أي وقت" : "Switch Anytime"}</span>
          </Badge>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {modes.map((m, index) => (
            <Card key={m.title} variant="outlined" className="p-5">
              <div className="flex items-center gap-3">
                <span className="md-title-medium inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--md-sys-color-tertiary-container)] text-[var(--md-sys-color-on-tertiary-container)] tabular-figures">
                  {index + 1}
                </span>
                <div className="min-w-0">
                  <div className="md-label-medium text-[var(--md-sys-color-primary)]" dir="ltr">
                    {m.title}
                  </div>
                  <div className="md-title-medium text-[var(--md-sys-color-on-surface)]">
                    {isAr ? m.subAr : m.subEn}
                  </div>
                </div>
              </div>
              <p className="md-body-medium mt-3 text-[var(--md-sys-color-on-surface-variant)]">
                {isAr ? m.descAr : m.descEn}
              </p>
            </Card>
          ))}
        </div>
      </section>

      {/* Final CTA (Dialogs opened via Navbar / CTA buttons, hidden by default) */}
      <section id="auth-portal" className="scroll-mt-20 rounded-[var(--md-sys-shape-extra-large)] bg-[var(--md-sys-color-surface-container-low)] p-6 text-center sm:p-10">
        <div className="mx-auto max-w-2xl space-y-3">
          <h2 className="md-headline-small text-[var(--md-sys-color-on-surface)]">
            {isAr ? "جاهز لتحويل بياناتك إلى قرارات تنفيذية؟" : "Ready to Turn Data into Executive Decisions?"}
          </h2>
          <p className="md-body-medium text-[var(--md-sys-color-on-surface-variant)]">
            {isAr
              ? "جلسات محمية بملفات تعريف HttpOnly وCSRF وعزل كامل للمستأجرين."
              : "Protected by HttpOnly sessions, CSRF verification, and strict PostgreSQL tenant isolation."}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <Button
              type="button"
              variant="filled"
              onClick={() => onOpenAuth?.("login")}
              data-testid="landing-final-login-btn"
            >
              {isAr ? "تسجيل الدخول" : "Sign In"}
            </Button>
            <Button
              type="button"
              variant="outlined"
              onClick={() => onOpenAuth?.("register")}
              data-testid="landing-final-signup-btn"
            >
              {isAr ? "إنشاء حساب جديد" : "Create Account"}
            </Button>
          </div>
        </div>
      </section>
    </div>
  );
}
