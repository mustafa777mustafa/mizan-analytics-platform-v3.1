"""ORM model registry imported by Alembic metadata discovery."""

from app.db.base import Base
from app.modules.agents.models import ExecutionProposalModel
from app.modules.analytics.models import BusinessMemoryModel, DashboardModel, FinalReportModel
from app.modules.audit.models import AuditRecordModel
from app.modules.auth.models import UserModel, UserSessionModel
from app.modules.eda.models import DatasetProfileModel
from app.modules.preprocessing.models import (
    PreprocessingOperationLogModel,
    PreprocessingRecommendationModel,
)
from app.modules.projects.models import (
    DatasetMetadataModel,
    DatasetUploadSessionModel,
    DatasetVersionModel,
    ProjectModel,
    StorageCleanupOutboxModel,
)
from app.modules.sources.models import (
    DataFolderModel,
    DataLineageEdgeModel,
    DataSourceModel,
)
from app.modules.tenants.models import (
    TenantModel,
    WorkspaceMembershipModel,
    WorkspaceModel,
)
from app.modules.workflows.models import (
    KpiDefinitionModel,
    WorkflowRunModel,
    WorkflowStageModel,
)

__all__ = [
    "AuditRecordModel",
    "Base",
    "BusinessMemoryModel",
    "DashboardModel",
    "DataFolderModel",
    "DataLineageEdgeModel",
    "DataSourceModel",
    "DatasetMetadataModel",
    "DatasetProfileModel",
    "DatasetUploadSessionModel",
    "DatasetVersionModel",
    "ExecutionProposalModel",
    "FinalReportModel",
    "KpiDefinitionModel",
    "PreprocessingOperationLogModel",
    "PreprocessingRecommendationModel",
    "ProjectModel",
    "StorageCleanupOutboxModel",
    "TenantModel",
    "UserModel",
    "UserSessionModel",
    "WorkflowRunModel",
    "WorkflowStageModel",
    "WorkspaceMembershipModel",
    "WorkspaceModel",
]
