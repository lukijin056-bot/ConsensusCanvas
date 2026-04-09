import type { ConclusionDTO } from "@/types/chat";

type VerdictPanelProps = {
  conclusion: ConclusionDTO | null;
};

/** 半圆轨道的近似弧长（r=52 的半圆周长一半） */
const ARC_LEN = 163;

function SemiCircleGauge({ score }: { score: number }) {
  const pct = Math.min(100, Math.max(0, score));
  const dash = (pct / 100) * ARC_LEN;
  const glow =
    pct >= 70 ? "#4ade80" : pct >= 45 ? "#fbbf24" : "#f87171";

  return (
    <div className="relative mx-auto mt-2 h-[72px] w-[140px]">
      <svg
        className="overflow-visible"
        width="140"
        height="72"
        viewBox="0 0 140 72"
        aria-hidden
      >
        <defs>
          <filter id="gauge-glow" x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="2" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <path
          d="M 14 60 A 52 52 0 0 1 126 60"
          fill="none"
          stroke="rgba(55,65,81,0.9)"
          strokeWidth="10"
          strokeLinecap="round"
        />
        <path
          d="M 14 60 A 52 52 0 0 1 126 60"
          fill="none"
          stroke={glow}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${dash} ${ARC_LEN}`}
          filter="url(#gauge-glow)"
          className="transition-[stroke-dasharray] duration-700 ease-out"
        />
      </svg>
      <p className="absolute bottom-0 left-1/2 -translate-x-1/2 text-center font-mono text-lg font-semibold tabular-nums text-amber-100">
        {score}
      </p>
    </div>
  );
}

export function VerdictPanel({ conclusion }: VerdictPanelProps) {
  if (!conclusion) {
    return (
      <div className="pointer-events-none absolute bottom-4 right-4 z-20 w-[min(100%,20rem)] rounded-xl border border-white/10 bg-gray-900/75 px-4 py-3 text-xs text-gray-500 backdrop-blur-md">
        发送议题后，主席结论与立项得分将显示于此。
      </div>
    );
  }

  const score = conclusion.score;
  const barPct = score == null ? 0 : Math.min(100, Math.max(0, score));
  const gaugeScore = score ?? 0;
  const confidenceTone =
    conclusion.confidence === "high"
      ? "text-emerald-300"
      : conclusion.confidence === "low"
        ? "text-rose-300"
        : "text-amber-300";
  const verdictTone =
    conclusion.verdict === "建议立项"
      ? "text-emerald-200"
      : conclusion.verdict === "附条件立项"
        ? "text-amber-200"
        : conclusion.verdict === "建议继续论证"
          ? "text-cyan-200"
          : "text-rose-200";

  return (
    <div className="absolute bottom-4 right-4 z-20 w-[min(100%,22rem)] rounded-xl border border-amber-500/35 bg-gray-950/92 px-4 py-3 shadow-[0_0_24px_rgba(251,191,36,0.12)] backdrop-blur-md">
      <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-amber-400/90">
        立项结论面板
      </p>
      <p className={`mt-2 text-lg font-semibold ${verdictTone}`}>{conclusion.verdict}</p>
      <p className="mt-1 text-[11px] leading-relaxed text-gray-300/90">
        {conclusion.rationale || conclusion.summary}
      </p>

      <p className="mt-3 text-center text-[10px] font-medium uppercase tracking-wider text-gray-500">
        可行性评分（0–100）
      </p>
      {score != null ? (
        <SemiCircleGauge score={gaugeScore} />
      ) : (
        <p className="mt-2 text-center text-sm text-gray-500">得分未解析</p>
      )}

      <div className="mt-2">
        <div className="mb-1 flex items-center justify-between text-[11px] text-gray-400">
          <span>线性条</span>
          <span className="font-mono tabular-nums text-amber-200/95">
            {score != null ? `${score} / 100` : "—"}
          </span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-gray-800">
          <div
            className="h-full rounded-full bg-gradient-to-r from-amber-800 via-amber-500 to-amber-300 transition-[width] duration-700 ease-out"
            style={{ width: `${barPct}%` }}
          />
        </div>
      </div>

      <div className="mt-3 grid gap-2 text-[11px] leading-relaxed">
        {(conclusion.agreements?.length || conclusion.disagreements?.length) ? (
          <div className="grid gap-2">
            {conclusion.agreements?.length ? (
              <div>
                <p className="mb-1 font-semibold text-emerald-200/95">共识点</p>
                <ul className="space-y-0.5 text-emerald-100/85">
                  {conclusion.agreements.slice(0, 3).map((x, i) => (
                    <li key={`${x}-${i}`}>- {x}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {conclusion.disagreements?.length ? (
              <div>
                <p className="mb-1 font-semibold text-amber-200/95">分歧点</p>
                <ul className="space-y-0.5 text-amber-100/85">
                  {conclusion.disagreements.slice(0, 3).map((x, i) => (
                    <li key={`${x}-${i}`}>- {x}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {conclusion.bias_translation ? (
              <p className="text-cyan-100/85">偏见平衡：{conclusion.bias_translation}</p>
            ) : null}
          </div>
        ) : null}
        <div>
          <p className="mb-1 font-semibold text-gray-300">关键前提</p>
          {conclusion.key_conditions.length ? (
            <ul className="space-y-0.5 text-gray-400">
              {conclusion.key_conditions.slice(0, 5).map((x, i) => (
                <li key={`${x}-${i}`}>- {x}</li>
              ))}
            </ul>
          ) : (
            <p className="text-gray-500">- 暂无明确前提</p>
          )}
        </div>
        <div>
          <p className="mb-1 font-semibold text-gray-300">下一步动作</p>
          <ul className="space-y-0.5 text-gray-300">
            {(conclusion.next_actions.length
              ? conclusion.next_actions
              : ["补齐信息后再发起评审"]
            )
              .slice(0, 5)
              .map((x, i) => (
                <li key={`${x}-${i}`}>- {x}</li>
              ))}
          </ul>
        </div>
        {conclusion.major_risks.length ? (
          <div>
            <p className="mb-1 font-semibold text-gray-300">主要风险</p>
            <ul className="space-y-0.5 text-rose-200/85">
              {conclusion.major_risks.slice(0, 5).map((x, i) => (
                <li key={`${x}-${i}`}>- {x}</li>
              ))}
            </ul>
          </div>
        ) : null}
        <p className={`text-[11px] font-medium ${confidenceTone}`}>
          结论置信度：{conclusion.confidence || "medium"}
        </p>
      </div>
    </div>
  );
}
