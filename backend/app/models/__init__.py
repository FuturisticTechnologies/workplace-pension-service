"""SQLAlchemy ORM models.

Import every model here so Alembic's autogenerate picks them up via the
shared ``Base.metadata``.
"""
from app.models.audit_log import AuditLog  # noqa: F401
from app.models.base import Base  # noqa: F401
from app.models.employee import Employee  # noqa: F401
from app.models.employment import EmploymentContract  # noqa: F401
from app.models.idempotency import IdempotencyKey  # noqa: F401
from app.models.identity import (  # noqa: F401
    ExternalIdentity,
    MfaCredential,
    MfaRecoveryCode,
    OidcLoginState,
    OidcProvider,
)
from app.models.ni import NationalInsuranceTaxYearReference  # noqa: F401
from app.models.paye import PayeTaxYearReference, TaxCodeHistory  # noqa: F401
from app.models.payroll import (  # noqa: F401
    PayPeriod,
    PayrollLedgerEntry,
    PayrollLineItem,
    PayrollRun,
    PayrollRunLine,
)
from app.models.pension import (  # noqa: F401
    PensionAssessment,
    PensionContribution,
    PensionMembership,
    PensionNotice,
    PensionPostponement,
    PensionRateReference,
    PensionRefund,
    PensionScheme,
    PensionSubmissionBatch,
    PensionSubmissionEvent,
)
from app.models.rbac import Permission, Role, RolePermission, UserTenantRole  # noqa: F401
from app.models.rti import (  # noqa: F401
    EmployeeRtiProfile,
    HmrcConnection,
    RtiEpsDetail,
    RtiReconciliationItem,
    RtiRetryJob,
    RtiSubmission,
    RtiSubmissionAttempt,
    RtiSubmissionEvent,
)
from app.models.statutory_payments import (  # noqa: F401
    SicknessAbsenceEpisode,
    StatutoryPaymentAllocation,
    StatutoryPaymentClaim,
    StatutoryPaymentRateReference,
)
from app.models.tenant import Tenant  # noqa: F401
from app.models.user import User  # noqa: F401
