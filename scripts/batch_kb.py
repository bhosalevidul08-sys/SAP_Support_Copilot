"""Generate a repeatable, module-stratified set of twenty KB drafts."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from app import kb, rag, retrieve  # noqa: E402
from eval.common import stratified_sample, update_metrics  # noqa: E402


def main() -> None:
    """Skip incidents that already have a current-prompt draft; time the new drafts.

    Drafts from an older prompt version are left in the register untouched (nothing is
    deleted); the current version gets one new draft per selected incident.
    """
    pool = retrieve.frame().query("source == 'TRN-1500' and split == 'test'")
    selected = stratified_sample(pool, 20, 'module', random_state=42)
    version = rag.KB_PROMPT_VERSION
    existing = {row['incident_id'] for row in kb.list_articles()
                if row['prompt_version'] == version}
    timings: list[float] = []
    rejected: list[str] = []
    for position, incident_id in enumerate(selected['incident_id'], 1):
        if incident_id in existing:
            print(f'{position}/20 {incident_id}: skip existing {version} article', flush=True)
            continue
        started = time.perf_counter()
        final = list(rag.kb_draft_stream(incident_id))[-1]
        if final['type'] != 'final':
            raise RuntimeError(str(final))
        timings.append(time.perf_counter() - started)
        if final.get('safety_blocked'):
            # The output scan rejected the draft; by design it was not saved.
            rejected.append(incident_id)
        print(f'{position}/20 {incident_id}: {timings[-1]:.3f}s'
              + (' (rejected by the output safety scan; not saved)'
                 if final.get('safety_blocked') else ''), flush=True)
    average = sum(timings) / len(timings) if timings else None
    print(f'Generated {len(timings)}, saved {len(timings) - len(rejected)}, rejected by '
          f'the safety scan {len(rejected)}; average seconds per draft: {average}')
    if timings:
        update_metrics('kb_batch', {'prompt_version': version,
                                   'created': len(timings) - len(rejected),
                                   'generated': len(timings), 'safety_rejected': rejected,
                                   'average_seconds': average,
                                   'selected_ids': selected['incident_id'].tolist(),
                                   'fake_llm': rag.get_settings().llm_fake,
                                   'cpu_only': rag.get_llm().options['num_gpu'] == 0,
                                   'draft_seconds': timings})


if __name__ == '__main__':
    main()
