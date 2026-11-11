"""Generate a repeatable, module-stratified set of twenty KB drafts."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from app import kb, rag, retrieve  # noqa: E402
from eval.common import stratified_sample, update_metrics  # noqa: E402


def main() -> None:
    """Skip existing articles and time newly generated drafts."""
    pool = retrieve.frame().query("source == 'TRN-1500' and split == 'test'")
    selected = stratified_sample(pool, 20, 'module', random_state=42)
    existing = {row['incident_id'] for row in kb.list_articles()}
    timings: list[float] = []
    for position, incident_id in enumerate(selected['incident_id'], 1):
        if incident_id in existing:
            print(f'{position}/20 {incident_id}: skip existing article', flush=True)
            continue
        started = time.perf_counter()
        final = list(rag.kb_draft_stream(incident_id))[-1]
        if final['type'] != 'final':
            raise RuntimeError(str(final))
        timings.append(time.perf_counter() - started)
        print(f'{position}/20 {incident_id}: {timings[-1]:.3f}s', flush=True)
    average = sum(timings) / len(timings) if timings else None
    print(f'Created {len(timings)}; average seconds per new draft: {average}')
    if timings:
        update_metrics('kb_batch', {'created': len(timings), 'average_seconds': average,
                                   'selected_ids': selected['incident_id'].tolist(),
                                   'fake_llm': rag.get_settings().llm_fake,
                                   'cpu_only': rag.get_llm().options['num_gpu'] == 0,
                                   'draft_seconds': timings})


if __name__ == '__main__':
    main()
