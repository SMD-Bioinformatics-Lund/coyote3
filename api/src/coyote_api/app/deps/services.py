# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Service dependency factories."""

from collections.abc import Callable
from functools import lru_cache, partial
from typing import TypeVar
from urllib.parse import urlsplit

from coyote.application.accounts.permissions import PermissionManagementService
from coyote.application.accounts.recovery import AccountRecoveryService
from coyote.application.accounts.roles import RoleManagementService
from coyote.application.accounts.service_tokens import ServiceTokens
from coyote.application.accounts.users import UserManagementService
from coyote.application.admin.app_controls import (
    AppControlsService,
    effective_audit_retention_days,
)
from coyote.application.audit.service import AuditService
from coyote.application.biomarker.biomarker_lookup import BiomarkerService
from coyote.application.classification.tiering import ResourceClassificationService
from coyote.application.classification.variant_annotation import ResourceAnnotationService
from coyote.application.common.query_service import CommonQueryService
from coyote.application.common.request_context import current_request_context
from coyote.application.dashboard.analytics import DashboardService
from coyote.application.dashboard.cache import DashboardMetricCache, invalidate_dashboard_metrics
from coyote.application.dna.structural_variants import DnaStructuralService
from coyote.application.dna.variant_analysis import DnaService
from coyote.application.ingest.service import InternalIngestService
from coyote.application.knowledgebase.oncokb_refresh import PublicOncoKbRefreshService
from coyote.application.knowledgebase.public_variants import PublicVariantAnnotations
from coyote.application.notifications.access import SampleNotificationAccess
from coyote.application.notifications.activity import ActivityNotificationService
from coyote.application.notifications.service import NotificationService
from coyote.application.public.catalog import PublicCatalogService
from coyote.application.query_rules.service import QueryRuleService
from coyote.application.query_rules.testing import QueryRuleTestingService
from coyote.application.reporting.clinical_rules.authoring import ClinicalRuleAuthoringService
from coyote.application.reporting.clinical_rules.testing import ClinicalRuleTestingService
from coyote.application.reporting.dna_workflow import DNAWorkflowService
from coyote.application.reporting.report_library import ReportLibraryService
from coyote.application.reporting.rna_workflow import RNAWorkflowService
from coyote.application.resources.asp import AspService
from coyote.application.resources.aspc import AspcService
from coyote.application.resources.assay_groups import AssayGroupService
from coyote.application.resources.configuration_profiles import ConfigurationProfileService
from coyote.application.resources.configuration_promotions import ConfigurationPromotionService
from coyote.application.resources.diagnoses import DiagnosisService
from coyote.application.resources.fields import ResourceFieldService
from coyote.application.resources.isgl import IsglService
from coyote.application.resources.public_assay_catalog import PublicAssayCatalogManagementService
from coyote.application.resources.sample import ResourceSampleService
from coyote.application.rna.expression_analysis import RnaService
from coyote.application.sample.catalog import SampleCatalogService
from coyote.application.sample.coverage import CoverageService
from coyote.config.factory_defaults import factory_value
from coyote.config.policy import get_runtime_environment
from coyote_mongo.config.collections import DeploymentDataScope
from coyote_mongo.config.operational_collections import (
    OPERATIONAL_COLLECTIONS,
    get_api_sessions_collection_name,
    get_audit_events_collection_name,
)
from coyote_mongo.repositories.resource_reads import MongoResourceReadRepository
from coyote_mongo.sessions import MongoApiSessionRepository

from coyote_api.app.deps.repositories import get_store
from coyote_api.app.runtime_state import app as runtime_app
from coyote_api.config.backend import audit_context_from_runtime
from coyote_api.config.factory_defaults import api_default
from coyote_api.config.security import get_api_session_ttl_seconds
from coyote_api.infra.external_sort import sorted_page
from coyote_api.infra.notifications.email import send_email, smtp_configured
from coyote_api.infra.observability.prometheus_metrics import observe_operation
from coyote_api.infra.report_images import get_plot
from coyote_api.security.passwords import hash_password
from coyote_api.services.provisioning.deployment_data import DeploymentDataService

ServiceT = TypeVar("ServiceT")
_service_cache_clearers: list[Callable[[], None]] = []


def _runtime_cached(factory: Callable[[], ServiceT]):
    """Cache a service until its owning runtime shuts down."""
    cached = lru_cache()(factory)
    _service_cache_clearers.append(cached.cache_clear)
    return cached


def clear_service_caches() -> None:
    """Discard services holding repositories from a closed runtime."""
    for clear in _service_cache_clearers:
        clear()


def _observed(service: ServiceT) -> ServiceT:
    """Attach the deployment metrics adapter to an application service.

    Args:
        service: Constructed application service with measured operations.

    Returns:
        The same service, observing metrics without importing collectors in the core.
    """
    setattr(service, "operation_observer", observe_operation)
    return service


@_runtime_cached
def get_admin_user_service() -> UserManagementService:
    """Return the admin user-management service."""
    from coyote_api.security.password_flows import issue_password_token_for_user, notify_user_change

    return UserManagementService.from_store(
        get_store(),
        password_hasher=hash_password,
        password_token_issuer=issue_password_token_for_user,
        user_change_notifier=notify_user_change,
    )


@_runtime_cached
def get_admin_role_service() -> RoleManagementService:
    """Return the admin role-management service."""
    return RoleManagementService.from_store(get_store())


@_runtime_cached
def get_permission_management_service() -> PermissionManagementService:
    """Return the permission-management service."""
    return PermissionManagementService.from_store(get_store())


@_runtime_cached
def get_admin_panel_service() -> AspService:
    """Return the assay-panel management service."""
    return AspService.from_store(get_store())


def get_admin_diagnosis_service() -> DiagnosisService:
    """Build the assay-owned diagnosis management service."""
    return DiagnosisService.from_store(get_store())


def get_admin_assay_group_service() -> AssayGroupService:
    """Build registry administration against the operational database."""
    return AssayGroupService(get_store().assay_group_repository)


@_runtime_cached
def get_admin_genelist_service() -> IsglService:
    """Return the genelist management service."""
    return IsglService.from_store(get_store())


@_runtime_cached
def get_admin_aspc_service() -> AspcService:
    """Return the assay-configuration management service."""
    return AspcService.from_store(get_store())


@_runtime_cached
def get_configuration_profile_service() -> ConfigurationProfileService:
    """Return reusable source-profile authoring and publication workflows."""
    return ConfigurationProfileService(get_store().configuration_profile_repository)


@_runtime_cached
def get_configuration_promotion_service() -> ConfigurationPromotionService:
    """Return exact-source environment promotion and independent approval workflows."""
    store = get_store()
    return ConfigurationPromotionService(
        store.configuration_profile_repository, store.assay_configuration_repository
    )


@_runtime_cached
def get_admin_sample_service() -> ResourceSampleService:
    """Return the admin sample-management service."""
    from coyote_mongo.repositories.sample_deletion import SampleDeletionRepository

    store = get_store()
    deletion = SampleDeletionRepository(
        store, reports_root=runtime_app.config.get("REPORTS_BASE_PATH", "reports")
    )
    return _observed(ResourceSampleService.from_store(store, sample_deleter=deletion.delete))


@_runtime_cached
def get_resource_field_service() -> ResourceFieldService:
    """Return individual read-only metadata fields for service-facing resource lookups."""
    return ResourceFieldService.from_store(get_store())


def get_admin_public_assay_catalog_service() -> PublicAssayCatalogManagementService:
    """Return the public assay catalog administration service."""
    service = PublicAssayCatalogManagementService.from_store(get_store())
    service.notification_service = get_notification_service()
    return service


@_runtime_cached
def get_coverage_service() -> CoverageService:
    """Return the coverage service."""
    return CoverageService.from_store(get_store())


@_runtime_cached
def get_dashboard_service() -> DashboardService:
    """Return the dashboard service."""
    return _observed(
        DashboardService.from_store(
            get_store(),
            config=runtime_app.config,
        )
    )


def get_dna_service() -> DnaService:
    """Return the DNA orchestration service."""
    return _observed(DnaService.from_store(get_store(), page_sorter=sorted_page))


def get_biomarker_service() -> BiomarkerService:
    """Return the biomarker service."""
    return BiomarkerService.from_store(get_store())


def get_classification_service() -> ResourceClassificationService:
    """Return the resource-classification service."""
    return ResourceClassificationService.from_store(get_store())


def get_resource_annotation_service() -> ResourceAnnotationService:
    """Return the resource-annotation service."""
    return ResourceAnnotationService.from_store(get_store())


@_runtime_cached
def get_sample_catalog_service() -> SampleCatalogService:
    """Return the sample-catalog service."""
    return _observed(
        SampleCatalogService.from_store(
            get_store(),
            reports_base_path=runtime_app.config.get("REPORTS_BASE_PATH", ""),
        )
    )


def get_rna_service() -> RnaService:
    """Return the RNA orchestration service."""
    return RnaService.from_store(get_store(), page_sorter=sorted_page)


def get_dna_structural_service() -> DnaStructuralService:
    """Return the DNA structural service."""
    return DnaStructuralService.from_store(get_store(), page_sorter=sorted_page)


def get_report_library_service() -> ReportLibraryService:
    """Return the read-only saved report library service."""
    return ReportLibraryService.from_store(get_store())


def get_clinical_rule_authoring_service() -> ClinicalRuleAuthoringService:
    """Return the governed clinical rule authoring service."""
    return ClinicalRuleAuthoringService.from_store(
        get_store(), notification_service=get_notification_service()
    )


def get_query_rule_service() -> QueryRuleService:
    """Bind query-rule authoring and resolution to the application repositories."""
    return QueryRuleService.from_store(get_store())


def get_query_rule_testing_service() -> QueryRuleTestingService:
    """Return the read-only stored-sample query comparison service."""
    return QueryRuleTestingService(get_store())


def get_clinical_rule_testing_service() -> ClinicalRuleTestingService:
    """Return the read-only clinical rule sample-testing service."""
    return ClinicalRuleTestingService.from_store(get_store(), plot_reader=get_plot)


def get_common_query_service() -> CommonQueryService:
    """Return the common query service."""
    return _observed(CommonQueryService.from_store(get_store()))


@_runtime_cached
def get_public_catalog_service() -> PublicCatalogService:
    """Return the public catalog service."""
    return PublicCatalogService.from_store(get_store())


def get_rna_workflow_service() -> RNAWorkflowService:
    """Return the RNA reporting workflow service."""
    return RNAWorkflowService.from_store(get_store())


def get_dna_workflow_service() -> DNAWorkflowService:
    """Return the DNA reporting workflow service."""
    return DNAWorkflowService.from_store(get_store(), plot_reader=get_plot)


def get_internal_ingest_service() -> InternalIngestService:
    """Return the internal ingest service."""
    from coyote_mongo.repositories.ingest_gateway import IngestCollectionGateway

    store = get_store()
    cache = (
        DashboardMetricCache(
            runtime_app.cache,
            fresh_seconds=int(
                runtime_app.config.get("DASHBOARD_METRIC_CACHE_TTL_SECONDS")
                or api_default("runtime.DASHBOARD_METRIC_CACHE_TTL_SECONDS")
            ),
            retention_seconds=int(
                runtime_app.config.get("DASHBOARD_METRIC_CACHE_RETENTION_SECONDS")
                or api_default("runtime.DASHBOARD_METRIC_CACHE_RETENTION_SECONDS")
            ),
        )
        if runtime_app.cache is not None
        else None
    )
    return InternalIngestService.from_store(
        store,
        collection_gateway=IngestCollectionGateway.from_store(store),
        dashboard_metrics_invalidator=lambda _store: invalidate_dashboard_metrics(cache),
        audit_service=get_audit_service(),
        notification_service=get_notification_service(),
        monitoring_group=str(
            runtime_app.config.get("ERROR_EMAIL_GROUP")
            or api_default("runtime.ERROR_EMAIL_GROUP", str)
        ),
    )


def get_service_tokens() -> ServiceTokens:
    """Bind managed service credentials to identity storage and current deployment registries."""
    from coyote.config.policy import get_runtime_environment
    from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS
    from coyote_mongo.repositories.service_tokens import MongoServiceTokenRepository

    from coyote_api.security.access import api_user_from_user_doc
    from coyote_api.security.policy import build_access_policy

    store = get_store()

    def load_user(username: str):
        """Reload the current active owner without retaining session permission claims."""
        document = store.user_repository.user_with_id(username)
        return (
            api_user_from_user_doc(document)
            if document and document.get("is_active", True)
            else None
        )

    def check_permission(actor, permission, context):
        """Use current role policies and authoritative assay groups for personal delegation."""
        context = dict(context or {})
        if context.get("asp_id"):
            panel = store.assay_panel_repository.get_asp(context["asp_id"])
            if not panel or not panel.get("is_active", True):
                return False
            context["asp_group"] = panel.get("asp_group") or ""
        if actor.is_superuser:
            return True
        policy = build_access_policy(
            user=actor,
            roles_repository=store.roles_repository,
            permissions_repository=store.permissions_repository,
        )
        return (
            policy.permission_allowed(actor, permission, context=context)
            if permission
            else policy.scope_allowed(actor, context)
        )

    return ServiceTokens(
        MongoServiceTokenRepository(
            store.identity_db[OPERATIONAL_COLLECTIONS.service_tokens],
            context=audit_context_from_runtime(runtime_app.config),
        ),
        users=store.user_repository,
        assays=store.assay_panel_repository,
        audience=get_runtime_environment(runtime_app.config),
        audit=get_audit_service(),
        user_loader=load_user,
        permission_check=check_permission,
    )


def get_api_session_repository() -> MongoApiSessionRepository:
    """Return the Mongo-backed API session repository."""
    from coyote_api.security.access import api_user_from_user_doc

    store = get_store()
    collection = store.identity_db[get_api_sessions_collection_name(runtime_app.config)]

    def _load_user(username: str):
        """Load an active user's API identity for session resolution.

        Args:
            username: User document ID to retrieve from the shared user repository.

        Returns:
            An API user, or None if the document is absent or is_active is falsy.
            A missing is_active flag is treated as active.
        """
        user_doc = store.user_repository.user_with_id(username)
        if not user_doc or not user_doc.get("is_active", True):
            return None
        return api_user_from_user_doc(user_doc)

    return MongoApiSessionRepository(
        collection,
        user_loader=_load_user,
        ttl_seconds=get_api_session_ttl_seconds(runtime_app.config),
        activity_interval_seconds=int(
            runtime_app.config.get(
                "API_SESSION_ACTIVITY_INTERVAL_SECONDS",
                api_default("runtime.API_SESSION_ACTIVITY_INTERVAL_SECONDS", int),
            )
        ),
        context=audit_context_from_runtime(runtime_app.config),
    )


def get_audit_service() -> AuditService | None:
    """Return the durable Mongo-backed audit service when runtime is initialized."""
    store = get_store()
    if store.identity_db is None:
        return None
    from pathlib import Path

    from coyote_mongo.repositories.audit import AuditRepository
    from coyote_mongo.repositories.audit_outbox import AuditOutboxRepository, audit_route
    from pymongo.write_concern import WriteConcern

    environment = get_runtime_environment(runtime_app.config)
    namespace = audit_route(runtime_app.config)
    return AuditService(
        AuditRepository(
            store.identity_db[get_audit_events_collection_name(runtime_app.config)].with_options(
                write_concern=WriteConcern("majority", j=True)
            ),
            operational_collection=store.identity_db[
                OPERATIONAL_COLLECTIONS.operational_audit_events
            ].with_options(write_concern=WriteConcern("majority", j=True)),
            outbox_route=namespace,
            outboxes=tuple(
                AuditOutboxRepository(db)
                for db in (
                    store.coyote_db,
                    store.identity_db,
                    store.knowledgebase_db,
                )
                if db is not None
            ),
            spool_directory=Path(
                runtime_app.config.get("LOG_ROOT") or api_default("runtime.LOG_ROOT", str)
            )
            / "audit-spool"
            / namespace,
        ),
        retention_days=effective_audit_retention_days(
            get_app_controls_repository(), runtime_app.config
        ),
        environment=environment,
        request_context=current_request_context,
    )


def get_deployment_data_service() -> DeploymentDataService:
    """Build the authenticated deployment-data service using the existing packaged seed loaders."""
    from coyote.config.governance_catalog import RBAC_CATALOG_DIR
    from coyote_mongo.repositories.deployment_data import DeploymentDataRepository

    from coyote_api.bootstrap.paths import REFERENCE_CATALOG_DIR
    from coyote_api.bootstrap.references import reference_bundle
    from coyote_api.infra.seed.documents import (
        build_seed_documents,
    )

    def load(actor: str, scope: DeploymentDataScope) -> dict[str, list[dict]]:
        """Validate packaged catalogs and stamp them with the authenticated installer identity."""
        documents = build_seed_documents(
            rbac_dir=RBAC_CATALOG_DIR,
            reference_dir=REFERENCE_CATALOG_DIR,
            actor=actor,
            include_knowledgebase=scope != "application",
        )
        if scope != "application":
            documents["vep_diagrams"] = reference_bundle().load_diagrams()
        return documents

    store = get_store()
    return DeploymentDataService(
        DeploymentDataRepository(
            store.coyote_db,
            store.knowledgebase_db,
            store.identity_db,
            context=audit_context_from_runtime(runtime_app.config),
        ),
        load,
        reference_metadata=lambda: reference_bundle().plan().model_dump(mode="json"),
    )


def get_email_config() -> dict:
    """Combine SMTP settings with the current application email switch."""
    return {
        **runtime_app.config,
        "EMAIL_ENABLED": get_app_controls_service().get_controls().email.enabled,
    }


def get_activity_notification_service() -> ActivityNotificationService:
    """Return the committed-activity notification delivery service."""
    from coyote_mongo.repositories.notification_activity import NotificationActivityRepository

    store = get_store()
    return ActivityNotificationService.from_store(
        store,
        config=runtime_app.config,
        activity_repository=NotificationActivityRepository.from_store(
            store, config=runtime_app.config
        ),
        sample_access=get_sample_notification_access(),
    )


def get_sample_notification_access() -> SampleNotificationAccess:
    """Bind notification scope resolution to the configured authorization engine."""
    from coyote_api.security.policy import build_access_policy

    return SampleNotificationAccess.from_store(get_store(), policy_factory=build_access_policy)


def get_notification_service() -> NotificationService:
    """Return the recipient-scoped notification service."""
    config = get_email_config()
    base = str(config.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    prefix = str(config.get("SCRIPT_NAME") or "").strip().rstrip("/")
    url = urlsplit(base)
    email_ready = smtp_configured(config) and url.scheme in {"http", "https"} and bool(url.netloc)
    return NotificationService.from_store(
        get_store(),
        retention_days=int(
            runtime_app.config.get(
                "NOTIFICATION_RETENTION_DAYS",
                int(factory_value("controls.RetentionControlDoc.notification_days")),
            )
        ),
        sample_access=get_sample_notification_access(),
        audit_service=get_audit_service(),
        email_sender=partial(send_email, config=config) if email_ready else None,
        inbox_url=f"{base}{prefix}/notifications" if email_ready else "",
    )


def get_app_controls_service() -> AppControlsService:
    """Return the DB-backed application controls service."""
    store = get_store()
    from coyote_mongo.repositories.report_artifact_erasure import report_erasure_backlog

    from coyote_api.infra.operational_runtime import cleanup_disk_logs

    return AppControlsService(
        get_app_controls_repository(),
        config=runtime_app.config,
        runtime_inspector=inspect_task_runtime,
        log_cleanup=cleanup_disk_logs,
        audit_service=get_audit_service(),
        index_conflicts_provider=lambda: getattr(
            getattr(store, "_adapter", None), "index_setup_conflicts", []
        ),
        erasure_status_provider=lambda: report_erasure_backlog(
            store.coyote_db, context=audit_context_from_runtime(runtime_app.config)
        ),
    )


def get_app_controls_repository():
    """Bind controls and audit retention to their independently configured databases."""
    from coyote_mongo.repositories.app_controls import MongoAppControlsRepository

    store = get_store()
    return MongoAppControlsRepository(
        store.coyote_db,
        identity_db=store.identity_db,
        config=runtime_app.config,
        context=audit_context_from_runtime(runtime_app.config),
    )


def inspect_task_runtime(*, enabled: bool, timeout: float) -> dict:
    """Bind the Celery runtime only when worker inspection is requested.

    Args:
        enabled: Whether controls permit application task execution.
        timeout: Worker inspection timeout in seconds.

    Returns:
        Observed worker and scheduler status from the infrastructure adapter.
    """
    from coyote_api.celery_app import celery_app
    from coyote_api.infra.operational_runtime import inspect_celery_runtime

    return inspect_celery_runtime(celery_app, enabled=enabled, timeout=timeout)


def get_public_oncokb_refresh_service() -> PublicOncoKbRefreshService:
    """Return the HGNC-backed public OncoKB reference refresh service."""
    from coyote_mongo.knowledgebase.public_oncokb import PublicOncoKbClient

    return PublicOncoKbRefreshService.from_store(
        get_store(),
        config=runtime_app.config,
        client=PublicOncoKbClient(
            base_url=str(runtime_app.config["ONCOKB_BASE_URL"]),
            timeout=float(
                runtime_app.config.get(
                    "ONCOKB_REQUEST_TIMEOUT_SECONDS",
                    api_default("http_clients.request_timeout_seconds", float),
                )
                or api_default("http_clients.request_timeout_seconds", float)
            ),
        ),
        audit_service=get_audit_service(),
    )


def get_public_variant_annotations() -> PublicVariantAnnotations:
    """Bind on-demand public lookups, current feature switches and local accession reads."""
    from coyote_mongo.knowledgebase.clinpgx_public import ClinPgxPublicClient
    from coyote_mongo.knowledgebase.public_oncokb import PublicOncoKbClient
    from coyote_mongo.knowledgebase.variant_lookups import PublicVariantLookups

    clients = PublicVariantLookups(
        oncokb=PublicOncoKbClient(
            base_url=runtime_app.config["ONCOKB_BASE_URL"],
            timeout=float(
                runtime_app.config.get(
                    "ONCOKB_REQUEST_TIMEOUT_SECONDS",
                    api_default("http_clients.request_timeout_seconds", float),
                )
            ),
        ),
        clinpgx=ClinPgxPublicClient(
            base_url=runtime_app.config["CLINPGX_BASE_URL"],
            timeout=float(
                runtime_app.config.get(
                    "CLINPGX_REQUEST_TIMEOUT_SECONDS",
                    api_default("http_clients.request_timeout_seconds", float),
                )
            ),
        ),
    )
    repository = get_dna_service().clinpgx_public_repository
    return PublicVariantAnnotations(
        oncokb_enabled=bool(
            runtime_app.config.get(
                "ONCOKB_PUBLIC_LOOKUPS_ENABLED",
                api_default("runtime.ONCOKB_PUBLIC_LOOKUPS_ENABLED", bool),
            )
        ),
        clinpgx_enabled=bool(
            runtime_app.config.get(
                "CLINPGX_PUBLIC_LOOKUPS_ENABLED",
                api_default("runtime.CLINPGX_PUBLIC_LOOKUPS_ENABLED", bool),
            )
        ),
        oncokb_lookup=clients.oncokb,
        clinpgx_lookup=clients.clinpgx,
        local_gene_lookup=lambda symbol: (
            repository.get_gene_record(symbol) if repository is not None else None
        ),
    )


@_runtime_cached
def get_resource_read_repository() -> MongoResourceReadRepository:
    """Bind safe metadata retrieval to the host's configured collections."""
    return MongoResourceReadRepository(get_store())


def get_account_recovery_service() -> AccountRecoveryService:
    """Compose username recovery with scoped identity storage and durable notifications."""

    from coyote_api.security.password_flows import issue_password_token_for_user

    return AccountRecoveryService(
        get_store().user_repository,
        get_notification_service(),
        issue_password_token_for_user,
        get_audit_service(),
    )
