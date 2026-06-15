#!/usr/bin/env python3
"""Test connectivity for all configured API providers."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.llm.provider_registry import ProviderRegistry


async def main():
    registry = ProviderRegistry.from_env()
    providers = registry.get_all()

    print(f"Found {len(providers)} providers in registry")
    print()

    results = []
    for p in providers:
        ok, msg = await registry.test_provider(p)
        status = "✅" if ok else "❌"
        print(f"  {status} {p.name:15s}  {p.base_url:45s}  ->  {msg[:60]}")
        results.append((p.name, ok, msg))

    print()
    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"Result: {passed}/{total} providers available")


if __name__ == "__main__":
    asyncio.run(main())
