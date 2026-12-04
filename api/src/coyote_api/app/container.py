# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""API-owned extension singletons."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Never

from coyote.domain.repository_protocols import (
    AssayConfigurationRepositoryProtocol,
    SampleRepositoryProtocol,
    VariantsRepositoryProtocol,
)

from coyote_api.infra.integrations.ldap import LdapManager

if TYPE_CHECKING:
    from coyote_mongo.knowledgebase.brcaexchange import BRCARepository
    from coyote_mongo.knowledgebase.civic import CivicRepository
    from coyote_mongo.knowledgebase.clinpgx_public import ClinPgxPublicRepository
    from coyote_mongo.knowledgebase.cosmic import CosmicRepository
    from coyote_mongo.knowledgebase.hgnc import HGNCRepository
    from coyote_mongo.knowledgebase.iarc_tp53 import IARCTP53Repository
    from coyote_mongo.knowledgebase.oncokb import OnkoKBRepository
    from coyote_mongo.knowledgebase.oncokb_public_cache import OncoKbPublicCacheRepository
    from coyote_mongo.knowledgebase.versions import KnowledgebaseVersionRepository
    from coyote_mongo.repositories.anno_vep import AnnoVepRepository
    from coyote_mongo.repositories.annotations import AnnotationsRepository
    from coyote_mongo.repositories.assay_diagnoses import AssayDiagnosisRepository
    from coyote_mongo.repositories.assay_groups import AssayGroupRepository
    from coyote_mongo.repositories.assay_panels import ASPRepository
    from coyote_mongo.repositories.bam_records import BamServiceRepository
    from coyote_mongo.repositories.biomarkers import BiomarkerRepository
    from coyote_mongo.repositories.blacklist import BlacklistRepository
    from coyote_mongo.repositories.clinical_rule_sets import (
        ClinicalRuleRevisionRepository,
        ClinicalRuleSetRepository,
    )
    from coyote_mongo.repositories.configuration_profiles import ConfigurationProfileRepository
    from coyote_mongo.repositories.copy_number_variants import CNVsRepository
    from coyote_mongo.repositories.coverage import CoverageRepository
    from coyote_mongo.repositories.d4_coverage import D4CoverageRepository
    from coyote_mongo.repositories.d4_coverage_blacklist import D4CoverageBlacklistRepository
    from coyote_mongo.repositories.edit_leases import MongoEditLeaseRepository
    from coyote_mongo.repositories.expression import ExpressionRepository
    from coyote_mongo.repositories.finding_comments import FindingCommentsRepository
    from coyote_mongo.repositories.fusions import FusionsRepository
    from coyote_mongo.repositories.gene_lists import ISGLRepository
    from coyote_mongo.repositories.ingest_jobs import IngestJobsRepository
    from coyote_mongo.repositories.notifications import NotificationsRepository
    from coyote_mongo.repositories.permissions import PermissionsRepository
    from coyote_mongo.repositories.pgx import PgxRepository
    from coyote_mongo.repositories.public_assay_catalog import PublicAssayCatalogRepository
    from coyote_mongo.repositories.public_assay_catalog_versions import (
        PublicAssayCatalogRevisionRepository,
        PublicAssayCatalogVersionRepository,
    )
    from coyote_mongo.repositories.query_rule_revisions import QueryRuleRevisionRepository
    from coyote_mongo.repositories.query_rules import QueryRuleRepository
    from coyote_mongo.repositories.reported_variants import ReportedVariantsRepository
    from coyote_mongo.repositories.reports import ReportRepository
    from coyote_mongo.repositories.rna_classification import RNAClassificationRepository
    from coyote_mongo.repositories.rna_expression import RNAExpressionRepository
    from coyote_mongo.repositories.rna_quality import RNAQCRepository
    from coyote_mongo.repositories.roles import RolesRepository
    from coyote_mongo.repositories.sample_comments import SampleCommentsRepository
    from coyote_mongo.repositories.translocations import TranslocsRepository
    from coyote_mongo.repositories.users import UsersRepository
    from coyote_mongo.repositories.vep_metadata import VEPMetaRepository
    from coyote_mongo.runtime_adapter import MongoAdapter

    from coyote_api.app.runtime_setup import ApiRuntimeContext


class _LazyRepositoryProxy:
    """Placeholder object used until runtime initializes the store."""

    def __getattr__(self, _name: str) -> Callable[..., Never]:
        """Return a callable that rejects repository use before initialization.

        Args:
            _name: Requested repository member, ignored by this placeholder.

        Returns:
            A callable that raises RuntimeError when invoked, not on lookup.
        """

        def _missing(*_args: object, **_kwargs: object) -> Never:
            """Reject calls to an uninitialized repository.

            Args:
                *_args: Positional repository arguments, ignored.
                **_kwargs: Keyword repository arguments, ignored.

            Raises:
                RuntimeError: Always, because persistence has not been initialized.
            """
            raise RuntimeError("Persistence repository used before API runtime initialization")

        return _missing


class MongoStore:
    """Singleton container for the MongoAdapter and its repositories.

    After ``init_from_app`` the adapter's attributes (repositories, collections,
    client, databases) are available directly on this object.
    """

    # Statically declare repository attributes so type checkers and IDEs can
    # understand the runtime-populated store surface.
    annotation_repository: AnnotationsRepository
    edit_lease_repository: MongoEditLeaseRepository
    assay_configuration_repository: AssayConfigurationRepositoryProtocol
    assay_panel_repository: ASPRepository
    assay_diagnosis_repository: AssayDiagnosisRepository
    configuration_profile_repository: ConfigurationProfileRepository
    assay_group_repository: AssayGroupRepository
    bam_record_repository: BamServiceRepository
    biomarker_repository: BiomarkerRepository
    pgx_repository: PgxRepository
    ingest_jobs_repository: IngestJobsRepository
    public_assay_catalog_repository: PublicAssayCatalogRepository
    public_assay_catalog_version_repository: PublicAssayCatalogVersionRepository
    public_assay_catalog_revision_repository: PublicAssayCatalogRevisionRepository
    blacklist_repository: BlacklistRepository
    brca_repository: BRCARepository
    clinpgx_public_repository: ClinPgxPublicRepository
    clinical_rule_revision_repository: ClinicalRuleRevisionRepository
    clinical_rule_set_repository: ClinicalRuleSetRepository
    query_rule_repository: QueryRuleRepository
    civic_repository: CivicRepository
    copy_number_variant_repository: CNVsRepository
    cosmic_repository: CosmicRepository
    knowledgebase_version_repository: KnowledgebaseVersionRepository
    d4_coverage_repository: D4CoverageRepository
    coverage_repository: CoverageRepository
    expression_repository: ExpressionRepository
    fusion_repository: FusionsRepository
    d4_coverage_blacklist_repository: D4CoverageBlacklistRepository
    hgnc_repository: HGNCRepository
    iarc_tp53_repository: IARCTP53Repository
    gene_list_repository: ISGLRepository
    oncokb_repository: OnkoKBRepository
    permissions_repository: PermissionsRepository
    notification_repository: NotificationsRepository
    reported_variant_repository: ReportedVariantsRepository
    report_repository: ReportRepository
    rna_classification_repository: RNAClassificationRepository
    rna_expression_repository: RNAExpressionRepository
    rna_quality_repository: RNAQCRepository
    roles_repository: RolesRepository
    sample_repository: SampleRepositoryProtocol
    sample_comment_repository: SampleCommentsRepository
    finding_comment_repository: FindingCommentsRepository
    translocation_repository: TranslocsRepository
    user_repository: UsersRepository
    variant_repository: VariantsRepositoryProtocol
    vep_metadata_repository: VEPMetaRepository

    anno_vep_repository: AnnoVepRepository
    query_rule_revision_repository: QueryRuleRevisionRepository
    oncokb_public_cache_repository: OncoKbPublicCacheRepository

    _adapter: MongoAdapter | None

    def __init__(self) -> None:
        """Initialize empty database handles and deferred-failure repository proxies."""
        self._adapter = None
        self._bound_names: set[str] = set()
        self.reset()

    def reset(self) -> None:
        """Close any bound adapter and replace database handles and repository proxies."""
        previous = self._adapter
        self._adapter = None
        for name in self._bound_names:
            delattr(self, name)
        self._bound_names.clear()
        self.client = None
        self.coyote_db = None
        self.identity_db = None
        self.knowledgebase_db = None
        self.bam_db = None
        for name in MongoStore.__annotations__:
            if name.endswith("_repository"):
                setattr(self, name, _LazyRepositoryProxy())
        if previous is not None:
            previous.close()

    def init_from_app(self, runtime: ApiRuntimeContext) -> None:
        """Initialize and ping a Mongo adapter before exposing its public attributes.

        Args:
            runtime: API runtime supplying cached package settings, logger and optional cache.

        Raises:
            RuntimeError: The adapter ping raises ConnectionFailure; the new
                adapter is closed and the failure is logged before raising.

        Notes:
            Failed setup preserves the previous binding. Successful replacement
            closes the old adapter and removes its public attributes.
        """
        from coyote_mongo.runtime_adapter import MongoAdapter
        from pymongo.errors import ConnectionFailure

        from coyote_api.infra.observability.prometheus_metrics import observe_operation

        adapter = MongoAdapter(operation_observer=observe_operation)
        try:
            adapter.initialize(
                runtime.backend_settings.mongo,
                logger=runtime.logger,
                cache=runtime.cache,
            )
            adapter.ping()
            bindings = adapter.runtime_bindings()
        except ConnectionFailure as exc:
            adapter.close()
            runtime.logger.error("MongoDB connection failed: %s", exc)
            raise RuntimeError("Could not connect to MongoDB.") from exc
        except BaseException:
            adapter.close()
            raise
        try:
            self.reset()
        except BaseException:
            adapter.close()
            raise
        self._adapter = adapter
        for name, value in bindings.items():
            setattr(self, name, value)
            self._bound_names.add(name)


store = MongoStore()
ldap_manager = LdapManager()
