import React, { useState, useRef, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';

export type TooltipPlacement = 'top' | 'bottom' | 'left' | 'right';
export type TooltipBadgeTone = 'violet' | 'amber' | 'emerald' | 'sky' | 'rose' | 'zinc';

interface TooltipProps {
  title?: string;
  content: React.ReactNode;
  badge?: string;
  badgeTone?: TooltipBadgeTone;
  placement?: TooltipPlacement;
  delay?: number;
  maxWidth?: number;
  disabled?: boolean;
  className?: string;
  children: React.ReactNode;
}

const BADGE_CLASSES: Record<TooltipBadgeTone, string> = {
  violet: 'bg-violet-500/20 text-violet-200 border-violet-500/35',
  amber: 'bg-amber-500/20 text-amber-200 border-amber-500/35',
  emerald: 'bg-emerald-500/20 text-emerald-200 border-emerald-500/35',
  sky: 'bg-sky-500/20 text-sky-200 border-sky-500/35',
  rose: 'bg-rose-500/20 text-rose-200 border-rose-500/35',
  zinc: 'bg-white/[0.08] text-zinc-300 border-white/[0.12]',
};

export const Tooltip: React.FC<TooltipProps> = ({
  title,
  content,
  badge,
  badgeTone = 'violet',
  placement = 'top',
  delay = 110,
  maxWidth = 264,
  disabled = false,
  className = 'inline-flex',
  children,
}) => {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number; actualPlacement: TooltipPlacement } | null>(null);
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const tipRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const hide = useCallback(() => {
    clearTimer();
    setOpen(false);
    setCoords(null);
  }, []);

  const show = useCallback(() => {
    if (disabled || (!content && !title)) return;
    clearTimer();
    timerRef.current = window.setTimeout(() => {
      setOpen(true);
    }, delay);
  }, [disabled, content, title, delay]);

  const computePosition = useCallback(() => {
    const tr = triggerRef.current;
    const tip = tipRef.current;
    if (!tr || !tip) return;

    const r = tr.getBoundingClientRect();
    const tw = tip.offsetWidth || Math.min(maxWidth, 240);
    const th = tip.offsetHeight || 48;
    const gap = 8;
    const margin = 8;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let actual: TooltipPlacement = placement;
    if (placement === 'top' && r.top - th - gap < margin && vh - r.bottom > r.top) {
      actual = 'bottom';
    } else if (placement === 'bottom' && r.bottom + th + gap > vh - margin && r.top > vh - r.bottom) {
      actual = 'top';
    } else if (placement === 'left' && r.left - tw - gap < margin && vw - r.right > r.left) {
      actual = 'right';
    } else if (placement === 'right' && r.right + tw + gap > vw - margin && r.left > vw - r.right) {
      actual = 'left';
    }

    let top = 0;
    let left = 0;
    if (actual === 'top') {
      top = r.top - th - gap;
      left = r.left + r.width / 2 - tw / 2;
    } else if (actual === 'bottom') {
      top = r.bottom + gap;
      left = r.left + r.width / 2 - tw / 2;
    } else if (actual === 'left') {
      top = r.top + r.height / 2 - th / 2;
      left = r.left - tw - gap;
    } else {
      top = r.top + r.height / 2 - th / 2;
      left = r.right + gap;
    }

    left = Math.max(margin, Math.min(vw - tw - margin, left));
    top = Math.max(margin, Math.min(vh - th - margin, top));
    setCoords({ top, left, actualPlacement: actual });
  }, [placement, maxWidth]);

  useEffect(() => {
    if (!open) return;
    computePosition();
    const raf = window.requestAnimationFrame(computePosition);
    const onScrollOrResize = () => hide();
    window.addEventListener('scroll', onScrollOrResize, true);
    window.addEventListener('resize', onScrollOrResize);
    window.addEventListener('blur', onScrollOrResize);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener('scroll', onScrollOrResize, true);
      window.removeEventListener('resize', onScrollOrResize);
      window.removeEventListener('blur', onScrollOrResize);
    };
  }, [open, computePosition, hide]);

  useEffect(() => () => clearTimer(), []);

  return (
    <>
      <span
        ref={triggerRef}
        className={className}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        onPointerDown={hide}
      >
        {children}
      </span>
      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={tipRef}
            role="tooltip"
            style={{
              top: coords ? `${coords.top}px` : '-9999px',
              left: coords ? `${coords.left}px` : '-9999px',
              maxWidth: `${maxWidth}px`,
              opacity: coords ? undefined : 0,
            }}
            className="fixed z-[9999] pointer-events-none px-3 py-2 rounded-xl bg-[#16161C]/95 backdrop-blur-xl border border-white/[0.14] shadow-[0_12px_36px_rgba(0,0,0,0.68),0_0_0_1px_rgba(139,92,246,0.12)] text-left animate-tooltip-in"
          >
            {(title || badge) && (
              <div className="flex items-center justify-between gap-2 mb-0.5">
                {title && <span className="text-[11px] font-semibold text-zinc-100 leading-snug">{title}</span>}
                {badge && (
                  <span className={`text-[9px] font-semibold px-1.5 py-0.5 rounded border shrink-0 ${BADGE_CLASSES[badgeTone]}`}>
                    {badge}
                  </span>
                )}
              </div>
            )}
            <div className="text-[11px] text-zinc-300/95 leading-relaxed whitespace-pre-line">{content}</div>
          </div>,
          document.body
        )}
    </>
  );
};

export default Tooltip;
