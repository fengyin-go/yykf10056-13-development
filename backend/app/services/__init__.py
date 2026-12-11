"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.field import FieldService
from app.services.season import SeasonService
from app.services.machine import MachineService
from app.services.task import TaskService
from app.services.tillage import TillageService
from app.services.seed import SeedService
from app.services.seedclaim import SeedClaimService
from app.services.irrigate import IrrigateService
from app.services.fertilize import FertilizeService
from app.services.pesticide import PesticideService
from app.services.harvest import HarvestService
from app.services.drying import DryingService
from app.services.storage import StorageService
from app.services.quality import QualityService
from app.services.change import ChangeService
from app.services.progress import ProgressService
from app.services.note import NoteService
from app.services.handover import HandoverService
from app.services.seasonplan import SeasonplanService
from app.services.cropyield import CropyieldService
from app.services.soil import SoilService

_seed_claim_service = SeedClaimService()

SERVICES: dict[str, BaseModuleService] = {
    "field": FieldService(),
    "season": SeasonService(),
    "machine": MachineService(),
    "task": TaskService(),
    "tillage": TillageService(),
    "seed": SeedService(),
    # 播种受领联主模块；以下别名指向同一领域服务与同一份持久化记录，
    # 便于按不同接口习惯（claim/sowclaim）访问同一套受领联。
    "seedclaim": _seed_claim_service,
    "claim": _seed_claim_service,
    "sowclaim": _seed_claim_service,
    "seed-claim": _seed_claim_service,
    "irrigate": IrrigateService(),
    "fertilize": FertilizeService(),
    "pesticide": PesticideService(),
    "harvest": HarvestService(),
    "drying": DryingService(),
    "storage": StorageService(),
    "quality": QualityService(),
    "change": ChangeService(),
    "progress": ProgressService(),
    "note": NoteService(),
    "handover": HandoverService(),
    "seasonplan": SeasonplanService(),
    "cropyield": CropyieldService(),
    "soil": SoilService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
