"""Runs every extractor on one ad. The result holds only what the ad itself says."""

from __future__ import annotations

from src.extract.capacity import extract_ram, extract_storage
from src.extract.condition import extract_condition
from src.extract.cpu import extract_cpu
from src.extract.gpu import extract_gpu, extract_gpu_wattage
from src.extract.model import extract_brand, extract_model
from src.extract.screen import extract_screen_hz, extract_screen_resolution, extract_screen_size
from src.models import UNKNOWN, CpuSource, LaptopSpecs


def extract_specs(title: str, description: str, declared_condition: str = UNKNOWN) -> LaptopSpecs:
    text = (title, description)
    brand, model, cpu = extract_brand(*text), extract_model(*text), extract_cpu(*text)
    gpu, watts, ram = extract_gpu(*text), extract_gpu_wattage(*text), extract_ram(*text)
    storage_gb, storage_type = extract_storage(*text)
    size, hz = extract_screen_size(*text), extract_screen_hz(*text)
    resolution = extract_screen_resolution(*text)
    condition = extract_condition(declared_condition, *text)
    parts = (brand, model, cpu, gpu, watts, ram, storage_gb, storage_type, size, resolution, hz, condition)  # fmt: skip
    return LaptopSpecs(
        brand=brand.value,
        model=model.value,
        cpu=cpu.value,
        gpu=gpu.value,
        gpu_wattage=watts.value,
        ram_gb=ram.value,
        storage_gb=storage_gb.value,
        storage_type=storage_type.value,
        screen_size=size.value,
        screen_resolution=resolution.value,
        screen_hz=hz.value,
        condition=condition.value,
        conflicts=tuple(part.conflict for part in parts if part.conflict),
        cpu_source=CpuSource.UNKNOWN if cpu.value == UNKNOWN else CpuSource.AD,
    )
