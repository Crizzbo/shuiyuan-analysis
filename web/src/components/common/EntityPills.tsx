import React from 'react';
import { cleanEntityList, extractCanonicalTicker, isLikelyTradableTicker } from '../../utils/format';
import { TickerHoverCard } from './TickerHoverCard';
import { useCompanyNames } from '../../services/companyNames';

interface EntityPillsProps {
  entities?: string | string[];
  max?: number;
  onSelectTicker?: (ticker: string) => void;
  style?: React.CSSProperties;
}

export const EntityPills: React.FC<EntityPillsProps> = ({ entities, max = 3, onSelectTicker, style }) => {
  useCompanyNames(); // 名称表拉到后重新渲染，中文简称才能识别成可跳转的代码
  const list = cleanEntityList(entities, max);
  if (!list || list.length === 0) return null;

  return (
    <div style={style} className="inline-flex flex-wrap gap-1.5 items-center">
      {list.map((ent, i) => {
        const canonicalTicker = extractCanonicalTicker(ent);
        const canNavigate = Boolean(onSelectTicker && isLikelyTradableTicker(ent) && canonicalTicker);
        const pill = (
          <span
            key={!canNavigate ? i : undefined}
            onClick={(e) => {
              if (canNavigate && onSelectTicker) {
                e.stopPropagation();
                onSelectTicker(canonicalTicker);
              }
            }}
            className={`text-[11px] font-semibold px-2 py-0.5 rounded border transition-all ${
              canNavigate
                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800 hover:bg-emerald-100 dark:hover:bg-emerald-900/60 cursor-pointer shadow-2xs'
                : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
            }`}
            title={
              canNavigate
                ? `在个股深度研报中穿透分析 ${canonicalTicker}`
                : '宏观/机构实体标签（非个股可交易代码）'
            }
          >
            {ent}
          </span>
        );
        if (!canNavigate) return pill;
        return (
          <TickerHoverCard key={i} ticker={canonicalTicker} onSelectTicker={onSelectTicker}>
            {pill}
          </TickerHoverCard>
        );
      })}
    </div>
  );
};
