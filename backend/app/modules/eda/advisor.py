"""Deterministic, evidence-grounded AI Feature Advisor for dataset suitability assessment."""

from __future__ import annotations

from app.modules.eda.schemas import (
    ColumnProfileRead,
    ExploratoryContextRead,
    FeatureAdvisorItem,
    FeatureAdvisorResponse,
)


def _find_matching_columns(
    columns: list[ColumnProfileRead],
    keywords: tuple[str, ...],
    kinds: tuple[str, ...] | None = None,
) -> list[str]:
    matched: list[str] = []
    for col in columns:
        if kinds is not None and col.semantic_kind not in kinds:
            continue
        low = col.name.lower()
        if any(k in low for k in keywords):
            matched.append(col.name)
    return matched


def evaluate_feature_suitability(ctx: ExploratoryContextRead) -> FeatureAdvisorResponse:
    """Assess analytical feature suitability strictly from ExploratoryContext evidence."""
    cols = ctx.columns
    numeric_cols = [c for c in cols if c.semantic_kind == "numeric"]
    datetime_cols = [
        c
        for c in cols
        if c.semantic_kind == "datetime"
        or (
            c.semantic_kind in ("categorical", "text", "identifier")
            and c.datetime_invalid_count == 0
            and any(k in c.name.lower() for k in ("date", "time", "timestamp"))
        )
    ]
    categorical_cols = [c for c in cols if c.semantic_kind in ("categorical", "boolean")]
    identifier_cols = [c for c in cols if c.semantic_kind == "identifier"]

    sales_cols = _find_matching_columns(
        cols, ("sales", "revenue", "amount", "total", "price", "profit", "cost", "margin"), ("numeric",)
    )
    geo_cols = _find_matching_columns(
        cols, ("country", "city", "region", "state", "branch", "location", "territory", "area", "lat", "lon")
    )
    customer_cols = _find_matching_columns(
        cols, ("customer", "client", "account", "user", "buyer", "segment", "member")
    )
    product_cols = _find_matching_columns(
        cols, ("product", "item", "sku", "category", "brand", "service")
    )

    items: list[FeatureAdvisorItem] = []

    # 1. Descriptive Statistical Summary
    if ctx.row_count > 0 and (numeric_cols or categorical_cols):
        items.append(
            FeatureAdvisorItem(
                feature_key="statistical_summary",
                title_en="Descriptive Statistical Profiling",
                title_ar="التحليل الإحصائي الوصفي",
                status="recommended_now",
                confidence=0.98,
                rationale_en=(
                    f"Dataset has {ctx.row_count} rows, {len(numeric_cols)} numeric column(s), "
                    f"and {len(categorical_cols)} categorical column(s)."
                ),
                rationale_ar=(
                    f"تحتوي مجموعة البيانات على {ctx.row_count} صفاً و{len(numeric_cols)} عموداً رقمياً "
                    f"و{len(categorical_cols)} عموداً فئوياً."
                ),
                matched_columns=[c.name for c in (numeric_cols[:4] + categorical_cols[:3])],
                missing_prerequisites=[],
                suggested_next_step_en="Review distributions, missing ratios, and top categories in Stage 4 EDA.",
                suggested_next_step_ar="راجع التوزيعات ونسب القيم المفقودة وأكثر الفئات تكراراً في التحليل الاستكشافي.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="statistical_summary",
                title_en="Descriptive Statistical Profiling",
                title_ar="التحليل الإحصائي الوصفي",
                status="not_suitable",
                confidence=0.95,
                rationale_en="Dataset lacks sufficient non-identifier columns or rows for statistical profiling.",
                rationale_ar="تفتقر البيانات إلى أعمدة رقمية أو فئوية كافية لإجراء التحليل الإحصائي.",
                matched_columns=[],
                missing_prerequisites=["At least 1 numeric or categorical column with rows"],
                suggested_next_step_en="Verify ingested schema or upload a richer dataset.",
                suggested_next_step_ar="تحقق من بنية البيانات أو ارفع ملفاً يحتوي على أعمدة تحليلية.",
            )
        )

    # 2. Sales & Revenue Analysis
    if sales_cols and ctx.row_count >= 5:
        items.append(
            FeatureAdvisorItem(
                feature_key="sales_analysis",
                title_en="Sales & Revenue Performance",
                title_ar="تحليل المبيعات والإيرادات",
                status="recommended_now",
                confidence=0.9,
                rationale_en=f"Detected financial/sales numeric columns: {', '.join(sales_cols[:4])}.",
                rationale_ar=f"تم اكتشاف أعمدة مالية/مبيعات رقمية: {', '.join(sales_cols[:4])}.",
                matched_columns=sales_cols,
                missing_prerequisites=[],
                suggested_next_step_en="Generate total revenue, average order value, and margin KPIs.",
                suggested_next_step_ar="أنشئ مؤشرات إجمالي الإيرادات ومتوسط قيمة الطلب والهامش.",
            )
        )
    elif numeric_cols and ctx.row_count >= 5:
        items.append(
            FeatureAdvisorItem(
                feature_key="sales_analysis",
                title_en="Sales & Revenue Performance",
                title_ar="تحليل المبيعات والإيرادات",
                status="requires_additional_data",
                confidence=0.82,
                rationale_en="Numeric columns exist, but no explicit sales/revenue/amount/price column was detected.",
                rationale_ar="توجد أعمدة رقمية لكن لا يوجد عمود صريح للمبيعات أو الإيرادات أو السعر.",
                matched_columns=[c.name for c in numeric_cols[:3]],
                missing_prerequisites=["Sales, revenue, price, or amount column"],
                suggested_next_step_en="Map or rename a numeric metric if it represents revenue, or focus on domain KPIs.",
                suggested_next_step_ar="حدد العمود المالي إن وجد أو ركز على مؤشرات المجال المتاحة.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="sales_analysis",
                title_en="Sales & Revenue Performance",
                title_ar="تحليل المبيعات والإيرادات",
                status="not_suitable",
                confidence=0.93,
                rationale_en="No numeric or financial columns found in this dataset.",
                rationale_ar="لا توجد أعمدة رقمية أو مالية في مجموعة البيانات الحالية.",
                matched_columns=[],
                missing_prerequisites=["Numeric sales/revenue column"],
                suggested_next_step_en="Skip sales KPIs for this dataset.",
                suggested_next_step_ar="تجاوز مؤشرات المبيعات لهذه البيانات.",
            )
        )

    # 3. Time-Series Trend Analysis
    if datetime_cols and numeric_cols and ctx.row_count >= 8:
        items.append(
            FeatureAdvisorItem(
                feature_key="time_series_analysis",
                title_en="Time-Series Trend Analysis",
                title_ar="تحليل السلاسل الزمنية والاتجاهات",
                status="recommended_now",
                confidence=0.92,
                rationale_en=(
                    f"Detected date/time column(s) ({', '.join(c.name for c in datetime_cols[:2])}) "
                    f"paired with {len(numeric_cols)} numeric metric(s) across {ctx.row_count} rows."
                ),
                rationale_ar=(
                    f"تم اكتشاف عمود زمني ({', '.join(c.name for c in datetime_cols[:2])}) "
                    f"مع {len(numeric_cols)} مؤشر رقمي عبر {ctx.row_count} صفاً."
                ),
                matched_columns=[datetime_cols[0].name, numeric_cols[0].name],
                missing_prerequisites=[],
                suggested_next_step_en="Build a line chart grouped by date/month to inspect seasonality and trends.",
                suggested_next_step_ar="أنشئ رسماً خطياً مجمّعاً حسب التاريخ لمتابعة الاتجاهات والموسمية.",
            )
        )
    elif datetime_cols and numeric_cols:
        items.append(
            FeatureAdvisorItem(
                feature_key="time_series_analysis",
                title_en="Time-Series Trend Analysis",
                title_ar="تحليل السلاسل الزمنية والاتجاهات",
                status="potentially_useful",
                confidence=0.78,
                rationale_en=f"Date column exists, but sample size ({ctx.row_count} rows) is too small for reliable trends.",
                rationale_ar=f"يوجد عمود تاريخ، لكن عدد الصفوف ({ctx.row_count}) قليل لاستخراج اتجاه زمني موثوق.",
                matched_columns=[datetime_cols[0].name],
                missing_prerequisites=["At least 8+ historical time points"],
                suggested_next_step_en="Collect additional historical periods before relying on trend lines.",
                suggested_next_step_ar="أضف فترات زمنية تاريخية أكثر قبل الاعتماد على تحليل الاتجاه.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="time_series_analysis",
                title_en="Time-Series Trend Analysis",
                title_ar="تحليل السلاسل الزمنية والاتجاهات",
                status="not_suitable",
                confidence=0.94,
                rationale_en="No valid datetime column was detected in the schema.",
                rationale_ar="لم يتم اكتشاف أي عمود تاريخ أو وقت صالح في البيانات.",
                matched_columns=[],
                missing_prerequisites=["Datetime/timestamp column"],
                suggested_next_step_en="Use categorical comparison charts instead of time-series charts.",
                suggested_next_step_ar="استخدم رسوم المقارنة الفئوية بدلاً من السلاسل الزمنية.",
            )
        )

    # 4. Forecasting
    if datetime_cols and numeric_cols and ctx.row_count >= 24:
        items.append(
            FeatureAdvisorItem(
                feature_key="forecasting",
                title_en="Predictive Forecasting",
                title_ar="التنبؤ الزمني المستقبلي",
                status="recommended_now",
                confidence=0.84,
                rationale_en=f"Dataset provides {ctx.row_count} records with datetime and numeric targets.",
                rationale_ar=f"تحتوي البيانات على {ctx.row_count} سجلاً مع عمود زمني ومؤشرات رقمية.",
                matched_columns=[datetime_cols[0].name, numeric_cols[0].name],
                missing_prerequisites=[],
                suggested_next_step_en="Inspect seasonality and outlier distortion before forecasting.",
                suggested_next_step_ar="افحص الموسمية والقيم الشاذة قبل بناء نموذج التنبؤ.",
            )
        )
    elif datetime_cols and numeric_cols:
        items.append(
            FeatureAdvisorItem(
                feature_key="forecasting",
                title_en="Predictive Forecasting",
                title_ar="التنبؤ الزمني المستقبلي",
                status="potentially_useful",
                confidence=0.8,
                rationale_en=(
                    f"Only {ctx.row_count} rows available; reliable forecasting typically needs 24+ time periods."
                ),
                rationale_ar=(
                    f"يتوفر {ctx.row_count} صفاً فقط؛ التنبؤ الموثوق يتطلب عادة 24 فترة زمنية فأكثر."
                ),
                matched_columns=[datetime_cols[0].name],
                missing_prerequisites=["24+ sequential time observations"],
                suggested_next_step_en="Ingest more historical periods or combine with external time-series data.",
                suggested_next_step_ar="اربط بيانات تاريخية أطول لتحسين دقة التنبؤ.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="forecasting",
                title_en="Predictive Forecasting",
                title_ar="التنبؤ الزمني المستقبلي",
                status="not_suitable",
                confidence=0.95,
                rationale_en="Forecasting requires both a datetime axis and numeric target metrics.",
                rationale_ar="يتطلب التنبؤ وجود عمود زمني ومؤشرات رقمية مستهدفة.",
                matched_columns=[],
                missing_prerequisites=["Datetime column", "Numeric target column"],
                suggested_next_step_en="Do not enable forecasting for static non-temporal datasets.",
                suggested_next_step_ar="لا تفعّل التنبؤ للبيانات الثابتة غير المرتبطة بالزمن.",
            )
        )

    # 5. Customer / Entity Segmentation
    if customer_cols and numeric_cols and ctx.row_count >= 15:
        items.append(
            FeatureAdvisorItem(
                feature_key="customer_segmentation",
                title_en="Customer & Entity Segmentation",
                title_ar="تقسيم العملاء والشرائح",
                status="recommended_now",
                confidence=0.86,
                rationale_en=f"Entity identifiers ({', '.join(customer_cols[:2])}) and numeric metrics support cohort grouping.",
                rationale_ar=f"وجود معرّفات العملاء ({', '.join(customer_cols[:2])}) والمقاييس الرقمية يدعم التحليل الشرائحي.",
                matched_columns=customer_cols[:2] + [c.name for c in numeric_cols[:2]],
                missing_prerequisites=[],
                suggested_next_step_en="Segment by total spend, frequency, or category contribution.",
                suggested_next_step_ar="قسّم الشرائح حسب إجمالي الإنفاق أو التكرار أو الفئة.",
            )
        )
    elif categorical_cols and numeric_cols and ctx.row_count >= 10:
        items.append(
            FeatureAdvisorItem(
                feature_key="customer_segmentation",
                title_en="Customer & Entity Segmentation",
                title_ar="تقسيم العملاء والشرائح",
                status="potentially_useful",
                confidence=0.72,
                rationale_en="Categorical dimensions exist for group comparison, though no explicit customer column was detected.",
                rationale_ar="توجد أبعاد فئوية للمقارنة، لكن لا يوجد عمود صريح للعميل أو الحساب.",
                matched_columns=[categorical_cols[0].name],
                missing_prerequisites=["Explicit customer/account identifier"],
                suggested_next_step_en="Use category-level breakdown instead of customer-level cohorts.",
                suggested_next_step_ar="استخدم التقسيم حسب الفئات المتاحة بدلاً من شرائح العملاء.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="customer_segmentation",
                title_en="Customer & Entity Segmentation",
                title_ar="تقسيم العملاء والشرائح",
                status="requires_additional_data",
                confidence=0.85,
                rationale_en="Lacks entity/customer columns and sufficient rows for segmentation.",
                rationale_ar="تفتقر البيانات إلى أعمدة العملاء أو حجم صفوف كافٍ للتقسيم.",
                matched_columns=[],
                missing_prerequisites=["Customer/entity column", "15+ records"],
                suggested_next_step_en="Join CRM or customer dimension tables via Data Sources.",
                suggested_next_step_ar="اربط جدول العملاء من مركز مصادر البيانات.",
            )
        )

    # 6. Correlation Analysis
    if len(numeric_cols) >= 2 and ctx.row_count >= 10:
        strong = [c for c in ctx.numeric_correlations if abs(c.pearson_r) >= 0.5]
        items.append(
            FeatureAdvisorItem(
                feature_key="correlation_analysis",
                title_en="Multivariate Correlation Analysis",
                title_ar="تحليل الارتباطات المتعددة",
                status="recommended_now" if strong or len(numeric_cols) >= 2 else "low_value",
                confidence=0.88 if strong else 0.74,
                rationale_en=(
                    f"{len(numeric_cols)} numeric columns evaluated; {len(strong)} strong correlation pair(s) (|r| >= 0.50) found."
                ),
                rationale_ar=(
                    f"تم تقييم {len(numeric_cols)} عموداً رقمياً واكتشاف {len(strong)} ارتباط(ات) قوية (|r| >= 0.50)."
                ),
                matched_columns=[c.name for c in numeric_cols[:5]],
                missing_prerequisites=[],
                suggested_next_step_en="Explore scatter plots for strongly correlated numeric pairs.",
                suggested_next_step_ar="استكشف مخططات التشتت للأزواج الرقمية ذات الارتباط القوي.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="correlation_analysis",
                title_en="Multivariate Correlation Analysis",
                title_ar="تحليل الارتباطات المتعددة",
                status="not_suitable",
                confidence=0.92,
                rationale_en=f"Requires at least 2 non-identifier numeric columns (detected {len(numeric_cols)}).",
                rationale_ar=f"يتطلب عمودين رقميين غير معرّفين على الأقل (المتوفر: {len(numeric_cols)}).",
                matched_columns=[c.name for c in numeric_cols],
                missing_prerequisites=["2+ non-identifier numeric columns"],
                suggested_next_step_en="Use univariate distributions or categorical cross-tabulation instead.",
                suggested_next_step_ar="استخدم التوزيعات الأحادية أو المقارنة الفئوية بدلاً من الارتباط.",
            )
        )

    # 7. Geographic Analysis
    if geo_cols and ctx.row_count >= 5:
        items.append(
            FeatureAdvisorItem(
                feature_key="geographic_analysis",
                title_en="Geographic & Regional Breakdown",
                title_ar="التحليل الجغرافي والمناطق",
                status="recommended_now",
                confidence=0.89,
                rationale_en=f"Detected geographic columns: {', '.join(geo_cols[:4])}.",
                rationale_ar=f"تم اكتشاف أعمدة جغرافية: {', '.join(geo_cols[:4])}.",
                matched_columns=geo_cols,
                missing_prerequisites=[],
                suggested_next_step_en="Compare KPIs and volume across regions or branches.",
                suggested_next_step_ar="قارن المؤشرات والأحجام عبر المناطق أو الفروع.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="geographic_analysis",
                title_en="Geographic & Regional Breakdown",
                title_ar="التحليل الجغرافي والمناطق",
                status="not_suitable",
                confidence=0.93,
                rationale_en="No country, city, region, branch, or coordinate column found.",
                rationale_ar="لا توجد أعمدة دولة أو مدينة أو منطقة أو فرع أو إحداثيات.",
                matched_columns=[],
                missing_prerequisites=["Country/city/region column"],
                suggested_next_step_en="Skip regional breakdown unless geographic data is joined.",
                suggested_next_step_ar="تجاوز التحليل الجغرافي ما لم يتم ربط بيانات المناطق.",
            )
        )

    # 8. Product Performance
    if product_cols and numeric_cols:
        items.append(
            FeatureAdvisorItem(
                feature_key="product_performance",
                title_en="Product & Category Performance",
                title_ar="تحليل أداء المنتجات والفئات",
                status="recommended_now",
                confidence=0.88,
                rationale_en=f"Detected product/category column(s): {', '.join(product_cols[:3])}.",
                rationale_ar=f"تم اكتشاف أعمدة منتجات/فئات: {', '.join(product_cols[:3])}.",
                matched_columns=product_cols[:3] + [numeric_cols[0].name],
                missing_prerequisites=[],
                suggested_next_step_en="Rank top and bottom products by revenue, volume, or average value.",
                suggested_next_step_ar="رتب أعلى وأقل المنتجات أداءً حسب القيمة أو الحجم.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="product_performance",
                title_en="Product & Category Performance",
                title_ar="تحليل أداء المنتجات والفئات",
                status="low_value" if categorical_cols else "not_suitable",
                confidence=0.82,
                rationale_en="No explicit product/SKU/category column was detected.",
                rationale_ar="لم يتم العثور على عمود صريح للمنتج أو الفئة.",
                matched_columns=[],
                missing_prerequisites=["Product, SKU, or category column"],
                suggested_next_step_en="Focus on available categorical columns if relevant.",
                suggested_next_step_ar="ركز على الأعمدة الفئوية المتاحة عند الحاجة.",
            )
        )

    # 9. Anomaly & Outlier Detection
    outlier_cols = [c.name for c in numeric_cols if c.outliers_iqr_count > 0]
    if outlier_cols and ctx.row_count >= 12:
        items.append(
            FeatureAdvisorItem(
                feature_key="anomaly_detection",
                title_en="Outlier & Anomaly Detection",
                title_ar="كشف القيم الشاذة والانحرافات",
                status="recommended_now",
                confidence=0.9,
                rationale_en=f"IQR outliers detected in: {', '.join(outlier_cols[:4])}.",
                rationale_ar=f"تم رصد قيم شاذة (IQR) في: {', '.join(outlier_cols[:4])}.",
                matched_columns=outlier_cols,
                missing_prerequisites=[],
                suggested_next_step_en="Inspect box plots and decide whether to cap, filter, or retain outliers.",
                suggested_next_step_ar="راجع القيم الشاذة وحدد إن كانت بحاجة للمعالجة أو الاحتفاظ بها كإشارات حقيقية.",
            )
        )
    elif numeric_cols and ctx.row_count >= 12:
        items.append(
            FeatureAdvisorItem(
                feature_key="anomaly_detection",
                title_en="Outlier & Anomaly Detection",
                title_ar="كشف القيم الشاذة والانحرافات",
                status="low_value",
                confidence=0.79,
                rationale_en="Numeric columns show zero IQR outliers in the current dataset version.",
                rationale_ar="لا تظهر الأعمدة الرقمية قيماً شاذة وفق معيار IQR في النسخة الحالية.",
                matched_columns=[c.name for c in numeric_cols[:3]],
                missing_prerequisites=[],
                suggested_next_step_en="No immediate outlier cleanup required.",
                suggested_next_step_ar="لا توجد حاجة فورية لمعالجة القيم الشاذة.",
            )
        )
    else:
        items.append(
            FeatureAdvisorItem(
                feature_key="anomaly_detection",
                title_en="Outlier & Anomaly Detection",
                title_ar="كشف القيم الشاذة والانحرافات",
                status="not_suitable",
                confidence=0.9,
                rationale_en="Insufficient numeric variance or sample size for outlier detection.",
                rationale_ar="حجم العينة أو الأعمدة الرقمية غير كافٍ لكشف القيم الشاذة.",
                matched_columns=[],
                missing_prerequisites=["Numeric column(s) with 12+ rows"],
                suggested_next_step_en="Skip anomaly detection.",
                suggested_next_step_ar="تجاوز كشف القيم الشاذة.",
            )
        )

    # 10. Identifier redundancy warning if dataset is mostly IDs
    if len(identifier_cols) > 0 and len(identifier_cols) >= len(numeric_cols) + len(categorical_cols):
        items.append(
            FeatureAdvisorItem(
                feature_key="identifier_exclusion",
                title_en="Identifier Columns Excluded from Math",
                title_ar="استبعاد أعمدة المعرّفات من الحسابات",
                status="redundant",
                confidence=0.95,
                rationale_en=(
                    f"Detected {len(identifier_cols)} identifier column(s) "
                    f"({', '.join(c.name for c in identifier_cols[:3])}); averaging or summing IDs is misleading."
                ),
                rationale_ar=(
                    f"تم اكتشاف {len(identifier_cols)} عمود معرّف "
                    f"({', '.join(c.name for c in identifier_cols[:3])})؛ جمع أو حساب متوسط المعرّفات مضلّل."
                ),
                matched_columns=[c.name for c in identifier_cols],
                missing_prerequisites=[],
                suggested_next_step_en="Use identifier columns only for distinct counts or joins.",
                suggested_next_step_ar="استخدم المعرّفات فقط للعدّ الفريد أو الربط.",
            )
        )

    rec_now = sum(1 for i in items if i.status == "recommended_now")
    not_suit = sum(1 for i in items if i.status in ("not_suitable", "requires_additional_data"))
    summary_en = (
        f"Evaluated {len(items)} analytical capabilities across {ctx.row_count} rows and "
        f"{ctx.column_count} columns: {rec_now} recommended now, {not_suit} not suitable or missing data."
    )
    summary_ar = (
        f"تم تقييم {len(items)} ميزة تحليلية عبر {ctx.row_count} صفاً و{ctx.column_count} عموداً: "
        f"{rec_now} موصى بها الآن، و{not_suit} غير مناسبة أو تحتاج بيانات إضافية."
    )
    return FeatureAdvisorResponse(
        dataset_id=ctx.dataset_id,
        version_number=ctx.version_number,
        row_count=ctx.row_count,
        column_count=ctx.column_count,
        summary_en=summary_en,
        summary_ar=summary_ar,
        recommendations=items,
    )
