"""Declarative registry of all supported deterministic preprocessing operations."""

from typing import Any, Literal

from pydantic import BaseModel, Field

PreprocessingCategory = Literal[
    "missing_values",
    "duplicate_handling",
    "outlier_handling",
    "data_type_conversion",
    "data_standardization",
    "data_validation",
]
RiskLevel = Literal["low", "medium", "high"]


class ParameterSpec(BaseModel):
    """Allowed parameter definition for a preprocessing operation."""

    name: str
    param_type: Literal["string", "number", "integer", "boolean", "list_str"]
    required: bool = False
    default: Any = None
    choices: list[str] | None = None
    min_value: float | None = None
    max_value: float | None = None


class PreprocessingOperationSpec(BaseModel):
    """Catalog metadata for a single deterministic preprocessing operation."""

    key: str
    category: PreprocessingCategory
    title_en: str
    title_ar: str
    description_en: str
    description_ar: str
    risk_level: RiskLevel
    is_destructive: bool
    requires_columns: bool = True
    supports_numeric_only: bool = False
    reversible: bool = True
    parameters: list[ParameterSpec] = Field(default_factory=list)


PREPROCESSING_OPERATIONS: tuple[PreprocessingOperationSpec, ...] = (
    # A. Missing Values
    PreprocessingOperationSpec(
        key="missing_mean",
        category="missing_values",
        title_en="Fill Missing with Mean",
        title_ar="تعويض القيم المفقودة بالمتوسط",
        description_en="Impute missing numeric cells with the column arithmetic mean.",
        description_ar="تعويض القيم المفقودة في الأعمدة الرقمية بالمتوسط الحسابي.",
        risk_level="low",
        is_destructive=False,
        supports_numeric_only=True,
    ),
    PreprocessingOperationSpec(
        key="missing_median",
        category="missing_values",
        title_en="Fill Missing with Median",
        title_ar="تعويض القيم المفقودة بالوسيط",
        description_en="Impute missing numeric cells with the column median.",
        description_ar="تعويض القيم المفقودة في الأعمدة الرقمية بالوسيط الإحصائي.",
        risk_level="low",
        is_destructive=False,
        supports_numeric_only=True,
    ),
    PreprocessingOperationSpec(
        key="missing_mode",
        category="missing_values",
        title_en="Fill Missing with Mode",
        title_ar="تعويض القيم المفقودة بالمنوال",
        description_en="Impute missing cells with the most frequent value in each column.",
        description_ar="تعويض القيم المفقودة بالقيمة الأكثر تكراراً في كل عمود.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="missing_ffill",
        category="missing_values",
        title_en="Forward Fill Missing",
        title_ar="التعويض الأمامي للقيم المفقودة",
        description_en="Propagate last valid observation forward to fill missing cells.",
        description_ar="نشر آخر قيمة صالحة للأمام لتعبئة القيم المفقودة.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="missing_bfill",
        category="missing_values",
        title_en="Backward Fill Missing",
        title_ar="التعويض الخلفي للقيم المفقودة",
        description_en="Propagate next valid observation backward to fill missing cells.",
        description_ar="نشر القيمة الصالحة التالية للخلف لتعبئة القيم المفقودة.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="missing_constant",
        category="missing_values",
        title_en="Fill Missing with Constant",
        title_ar="تعويض القيم المفقودة بقيمة ثابتة",
        description_en="Replace missing cells with an explicit constant value.",
        description_ar="استبدال القيم المفقودة بقيمة ثابتة محددة.",
        risk_level="low",
        is_destructive=False,
        parameters=[ParameterSpec(name="fill_value", param_type="string", required=True, default="0")],
    ),
    PreprocessingOperationSpec(
        key="missing_drop_rows",
        category="missing_values",
        title_en="Remove Rows with Missing Values",
        title_ar="حذف الصفوف ذات القيم المفقودة",
        description_en="Drop rows containing missing values in the selected columns.",
        description_ar="حذف الصفوف التي تحتوي على قيم مفقودة في الأعمدة المحددة.",
        risk_level="high",
        is_destructive=True,
        requires_columns=False,
    ),
    PreprocessingOperationSpec(
        key="missing_drop_columns",
        category="missing_values",
        title_en="Remove Columns with Missing Values",
        title_ar="حذف الأعمدة ذات القيم المفقودة",
        description_en="Drop selected columns with high missing ratios.",
        description_ar="حذف الأعمدة المحددة ذات نسب الفقدان العالية.",
        risk_level="high",
        is_destructive=True,
    ),
    PreprocessingOperationSpec(
        key="missing_skip",
        category="missing_values",
        title_en="Skip Missing Value Handling",
        title_ar="تخطي معالجة القيم المفقودة",
        description_en="Leave missing values unchanged and record an explicit skip decision.",
        description_ar="ترك القيم المفقودة كما هي وتسجيل قرار التخطي.",
        risk_level="low",
        is_destructive=False,
        requires_columns=False,
    ),
    # B. Duplicate Handling
    PreprocessingOperationSpec(
        key="dup_full_row",
        category="duplicate_handling",
        title_en="Deduplicate Full Rows",
        title_ar="إزالة التكرار الكامل للصفوف",
        description_en="Remove exact full-row duplicates across all columns.",
        description_ar="إزالة الصفوف المتطابقة بالكامل عبر جميع الأعمدة.",
        risk_level="medium",
        is_destructive=True,
        requires_columns=False,
        parameters=[
            ParameterSpec(
                name="keep",
                param_type="string",
                default="first",
                choices=["first", "last"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="dup_selected_columns",
        category="duplicate_handling",
        title_en="Deduplicate by Selected Columns",
        title_ar="إزالة التكرار حسب أعمدة محددة",
        description_en="Remove duplicate rows matching on the selected subset of columns.",
        description_ar="إزالة الصفوف المكررة بناءً على مجموعة الأعمدة المحددة.",
        risk_level="medium",
        is_destructive=True,
        parameters=[
            ParameterSpec(
                name="keep",
                param_type="string",
                default="first",
                choices=["first", "last"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="dup_keep_first",
        category="duplicate_handling",
        title_en="Keep First Duplicate",
        title_ar="الإبقاء على التكرار الأول",
        description_en="Keep the first occurrence of duplicated records and drop subsequent ones.",
        description_ar="الإبقاء على أول ظهور للسجلات المكررة وحذف البقية.",
        risk_level="medium",
        is_destructive=True,
        requires_columns=False,
    ),
    PreprocessingOperationSpec(
        key="dup_keep_last",
        category="duplicate_handling",
        title_en="Keep Last Duplicate",
        title_ar="الإبقاء على التكرار الأخير",
        description_en="Keep the last occurrence of duplicated records and drop earlier ones.",
        description_ar="الإبقاء على آخر ظهور للسجلات المكررة وحذف السابقة.",
        risk_level="medium",
        is_destructive=True,
        requires_columns=False,
    ),
    PreprocessingOperationSpec(
        key="dup_remove",
        category="duplicate_handling",
        title_en="Remove All Duplicate Rows",
        title_ar="حذف جميع الصفوف المكررة",
        description_en="Remove all rows that appear more than once in the dataset.",
        description_ar="حذف جميع الصفوف التي تتكرر أكثر من مرة في البيانات.",
        risk_level="high",
        is_destructive=True,
        requires_columns=False,
    ),
    PreprocessingOperationSpec(
        key="dup_skip",
        category="duplicate_handling",
        title_en="Skip Duplicate Handling",
        title_ar="تخطي معالجة التكرار",
        description_en="Leave duplicate rows unchanged and record an explicit skip decision.",
        description_ar="ترك الصفوف المكررة دون تغيير وتسجيل التخطي.",
        risk_level="low",
        is_destructive=False,
        requires_columns=False,
    ),
    # C. Outlier Handling
    PreprocessingOperationSpec(
        key="outlier_iqr",
        category="outlier_handling",
        title_en="IQR Outlier Clipping",
        title_ar="معالجة القيم الشاذة بنطاق الربيعات (IQR)",
        description_en="Clip numeric values outside [Q1 - k*IQR, Q3 + k*IQR] to bounds.",
        description_ar="حصر القيم الرقمية الخارجة عن نطاق الربيعات ضمن الحدود المحسوبة.",
        risk_level="medium",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="multiplier", param_type="number", default=1.5, min_value=0.5, max_value=5.0)
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_zscore",
        category="outlier_handling",
        title_en="Z-Score Outlier Filtering",
        title_ar="تصفية القيم الشاذة بمعيار Z-Score",
        description_en="Filter rows whose absolute Z-score exceeds threshold.",
        description_ar="استبعاد الصفوف التي يتجاوز معامل Z-Score لها الحد المحدد.",
        risk_level="high",
        is_destructive=True,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="threshold", param_type="number", default=3.0, min_value=1.0, max_value=10.0)
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_winsorize",
        category="outlier_handling",
        title_en="Winsorize Quantiles",
        title_ar="تقييد القيم المتطرفة (Winsorization)",
        description_en="Clamp extreme values at specified lower and upper quantiles.",
        description_ar="تقييد القيم المتطرفة عند النسب المئوية الدنيا والعليا.",
        risk_level="medium",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="lower_quantile", param_type="number", default=0.05, min_value=0.0, max_value=0.49),
            ParameterSpec(name="upper_quantile", param_type="number", default=0.95, min_value=0.51, max_value=1.0),
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_cap",
        category="outlier_handling",
        title_en="Cap Outliers at Bounds",
        title_ar="تحديد سقف أدنى وأعلى للقيم الشاذة",
        description_en="Cap numeric column values between explicit lower and upper bounds.",
        description_ar="حصر القيم الرقمية بين حد أدنى وحد أعلى محددين.",
        risk_level="low",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="min_bound", param_type="number", required=False, default=None),
            ParameterSpec(name="max_bound", param_type="number", required=False, default=None),
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_filter",
        category="outlier_handling",
        title_en="Filter Outliers by IQR",
        title_ar="تصفية وحذف القيم الشاذة",
        description_en="Remove rows with numeric values outside IQR bounds.",
        description_ar="حذف الصفوف التي تقع قيمها خارج نطاق IQR.",
        risk_level="high",
        is_destructive=True,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="multiplier", param_type="number", default=1.5, min_value=0.5, max_value=5.0)
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_manual_review",
        category="outlier_handling",
        title_en="Flag Outliers for Manual Review",
        title_ar="وسم القيم الشاذة للمراجعة اليدوية",
        description_en="Append an outlier review flag column without deleting or modifying values.",
        description_ar="إضافة عمود وسم للمراجعة اليدوية دون حذف أو تعديل القيم.",
        risk_level="low",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="multiplier", param_type="number", default=1.5, min_value=0.5, max_value=5.0)
        ],
    ),
    PreprocessingOperationSpec(
        key="outlier_skip",
        category="outlier_handling",
        title_en="Skip Outlier Handling",
        title_ar="تخطي معالجة القيم الشاذة",
        description_en="Leave outliers unchanged and record an explicit skip decision.",
        description_ar="ترك القيم الشاذة دون تغيير وتسجيل التخطي.",
        risk_level="low",
        is_destructive=False,
        requires_columns=False,
    ),
    # D. Data Type Conversion
    PreprocessingOperationSpec(
        key="cast_integer",
        category="data_type_conversion",
        title_en="Convert to Integer",
        title_ar="تحويل إلى عدد صحيح (Integer)",
        description_en="Convert selected columns to nullable integer (Int64).",
        description_ar="تحويل الأعمدة المحددة إلى أعداد صحيحة.",
        risk_level="medium",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="cast_float",
        category="data_type_conversion",
        title_en="Convert to Float",
        title_ar="تحويل إلى عدد عشري (Float)",
        description_en="Convert selected columns to 64-bit floating-point numbers.",
        description_ar="تحويل الأعمدة المحددة إلى أعداد عشرية.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="cast_string",
        category="data_type_conversion",
        title_en="Convert to String",
        title_ar="تحويل إلى نص (String)",
        description_en="Convert selected columns to normalized text strings.",
        description_ar="تحويل الأعمدة المحددة إلى نصوص.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="cast_boolean",
        category="data_type_conversion",
        title_en="Convert to Boolean",
        title_ar="تحويل إلى منطقي (Boolean)",
        description_en="Parse truthy/falsy representations into boolean values.",
        description_ar="تحويل القيم المنطقية النصية أو الرقمية إلى Boolean.",
        risk_level="medium",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="cast_datetime",
        category="data_type_conversion",
        title_en="Convert to DateTime",
        title_ar="تحويل إلى تاريخ ووقت (DateTime)",
        description_en="Parse date/timestamp strings into ISO-8601 datetime values.",
        description_ar="تحويل النصوص الزمنية إلى صيغة تاريخ ووقت موحدة.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="cast_category",
        category="data_type_conversion",
        title_en="Convert to Category",
        title_ar="تحويل إلى فئة (Category)",
        description_en="Convert discrete values to categorical dtype.",
        description_ar="تحويل الأعمدة التصنيفية إلى نوع فئوي.",
        risk_level="low",
        is_destructive=False,
    ),
    # E. Data Standardization
    PreprocessingOperationSpec(
        key="std_text_normalize",
        category="data_standardization",
        title_en="Text Normalization",
        title_ar="توحيد النصوص",
        description_en="Trim whitespace and standardize letter casing.",
        description_ar="تنظيف المسافات وتوحيد حالة الأحرف في النصوص.",
        risk_level="low",
        is_destructive=False,
        parameters=[
            ParameterSpec(
                name="case",
                param_type="string",
                default="lower",
                choices=["lower", "upper", "title", "none"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="std_whitespace_cleanup",
        category="data_standardization",
        title_en="Whitespace Cleanup",
        title_ar="تنظيف المسافات الزائدة",
        description_en="Collapse repeated internal spaces and strip leading/trailing whitespace.",
        description_ar="إزالة المسافات الزائدة في بداية ونهاية ووسط النصوص.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="std_date_normalize",
        category="data_standardization",
        title_en="Date Format Normalization",
        title_ar="توحيد صيغ التواريخ",
        description_en="Normalize date columns to consistent ISO YYYY-MM-DD strings.",
        description_ar="توحيد أعمدة التواريخ إلى صيغة ISO قياسية.",
        risk_level="low",
        is_destructive=False,
        parameters=[
            ParameterSpec(name="output_format", param_type="string", default="%Y-%m-%d")
        ],
    ),
    PreprocessingOperationSpec(
        key="std_unit_standardize",
        category="data_standardization",
        title_en="Unit Standardization",
        title_ar="توحيد الوحدات الرقمية",
        description_en="Scale numeric column values by a deterministic conversion factor.",
        description_ar="تحويل قيم الأعمدة الرقمية باستخدام معامل تحويل محدد.",
        risk_level="medium",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="factor", param_type="number", required=True, default=1.0)
        ],
    ),
    PreprocessingOperationSpec(
        key="std_numeric_scaling",
        category="data_standardization",
        title_en="Numeric Scaling (MinMax / Z-Score)",
        title_ar="تقييس الأرقام (MinMax / Standard)",
        description_en="Scale numeric columns using Min-Max [0, 1] or Z-Score standardization.",
        description_ar="تقييس الأعمدة الرقمية باستخدام Min-Max أو المعيار الإحصائي.",
        risk_level="medium",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(
                name="method",
                param_type="string",
                default="minmax",
                choices=["minmax", "zscore"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="std_encoding",
        category="data_standardization",
        title_en="Categorical Encoding",
        title_ar="ترميز الفئات (Label / One-Hot)",
        description_en="Encode categorical columns deterministically via label codes or one-hot columns.",
        description_ar="ترميز الأعمدة الفئوية رقمياً أو عبر أعمدة ثنائية.",
        risk_level="medium",
        is_destructive=False,
        parameters=[
            ParameterSpec(
                name="method",
                param_type="string",
                default="label",
                choices=["label", "onehot"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="filter_rows",
        category="data_standardization",
        title_en="Filter Rows by Deterministic Rule",
        title_ar="تصفية الصفوف بقاعدة محددة",
        description_en="Keep only rows matching the exact comparison rule on the target column.",
        description_ar="الاحتفاظ بالصفوف المطابقة للشرط المحدد على العمود المستهدف فقط.",
        risk_level="high",
        is_destructive=True,
        parameters=[
            ParameterSpec(
                name="operator",
                param_type="string",
                required=True,
                default=">=",
                choices=["==", "!=", "<", "<=", ">", ">="],
            ),
            ParameterSpec(name="value", param_type="string", required=True),
        ],
    ),
    PreprocessingOperationSpec(
        key="select_columns",
        category="data_standardization",
        title_en="Select Columns",
        title_ar="اختيار الأعمدة",
        description_en="Keep only the selected columns in the dataset.",
        description_ar="الاحتفاظ بالأعمدة المحددة فقط في مجموعة البيانات.",
        risk_level="high",
        is_destructive=True,
    ),
    PreprocessingOperationSpec(
        key="rename_columns",
        category="data_standardization",
        title_en="Rename Columns",
        title_ar="إعادة تسمية الأعمدة",
        description_en="Rename selected columns using an explicit old->new mapping.",
        description_ar="إعادة تسمية الأعمدة المحددة باستخدام خريطة أسماء صريحة.",
        risk_level="low",
        is_destructive=False,
        requires_columns=False,
        parameters=[ParameterSpec(name="rename_map", param_type="string", required=True)],
    ),
    # F. Data Validation
    PreprocessingOperationSpec(
        key="val_null_constraint",
        category="data_validation",
        title_en="Validate Non-Null Constraint",
        title_ar="التحقق من عدم وجود قيم مفقودة",
        description_en="Verify selected columns contain zero null/missing cells.",
        description_ar="التحقق من خلو الأعمدة المحددة من القيم المفقودة.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="val_type_constraint",
        category="data_validation",
        title_en="Validate Data Type Constraint",
        title_ar="التحقق من نوع البيانات",
        description_en="Verify selected columns conform to the expected logical type.",
        description_ar="التحقق من مطابقة الأعمدة للنوع البياني المتوقع.",
        risk_level="low",
        is_destructive=False,
        parameters=[
            ParameterSpec(
                name="expected_type",
                param_type="string",
                default="numeric",
                choices=["numeric", "string", "boolean", "datetime"],
            )
        ],
    ),
    PreprocessingOperationSpec(
        key="val_range_constraint",
        category="data_validation",
        title_en="Validate Numeric Range",
        title_ar="التحقق من النطاق الرقمي",
        description_en="Verify numeric column values fall within [min_value, max_value].",
        description_ar="التحقق من وقوع القيم الرقمية ضمن الحد الأدنى والأعلى.",
        risk_level="low",
        is_destructive=False,
        supports_numeric_only=True,
        parameters=[
            ParameterSpec(name="min_value", param_type="number", required=False, default=None),
            ParameterSpec(name="max_value", param_type="number", required=False, default=None),
        ],
    ),
    PreprocessingOperationSpec(
        key="val_uniqueness",
        category="data_validation",
        title_en="Validate Column Uniqueness",
        title_ar="التحقق من فرادة القيم",
        description_en="Verify selected columns have no duplicate values.",
        description_ar="التحقق من عدم تكرار القيم في الأعمدة المحددة.",
        risk_level="low",
        is_destructive=False,
    ),
    PreprocessingOperationSpec(
        key="val_schema_consistency",
        category="data_validation",
        title_en="Validate Schema Consistency",
        title_ar="التحقق من اتساق المخطط (Schema)",
        description_en="Verify expected columns are present and dataset has non-zero columns.",
        description_ar="التحقق من وجود الأعمدة المتوقعة وسلامة بنية الجدول.",
        risk_level="low",
        is_destructive=False,
        requires_columns=False,
        parameters=[ParameterSpec(name="required_columns", param_type="list_str", default=[])],
    ),
)

OPERATION_REGISTRY: dict[str, PreprocessingOperationSpec] = {
    spec.key: spec for spec in PREPROCESSING_OPERATIONS
}


def get_operation_spec(operation_key: str) -> PreprocessingOperationSpec:
    """Return operation specification or raise KeyError if unsupported."""
    spec = OPERATION_REGISTRY.get(operation_key)
    if spec is None:
        raise KeyError(f"Unsupported preprocessing operation: {operation_key}")
    return spec


def list_operation_specs(category: PreprocessingCategory | None = None) -> list[PreprocessingOperationSpec]:
    """List registered preprocessing operations optionally filtered by category."""
    if category is None:
        return list(PREPROCESSING_OPERATIONS)
    return [op for op in PREPROCESSING_OPERATIONS if op.category == category]
