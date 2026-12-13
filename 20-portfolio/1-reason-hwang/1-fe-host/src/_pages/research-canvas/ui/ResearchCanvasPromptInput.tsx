"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { ClipboardCheck, FileSearch, GitCompareArrows, ScrollText, Sparkles, X, type LucideIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/shared/ui/popover";
import { Textarea } from "@/shared/ui/textarea";
import { readResearchCanvasSkills, type ResearchCanvasSkill } from "../api/research-canvas";

type SkillPicker = { source: "button" } | { source: "slash"; start: number; end: number; query: string };

const skillIcons = new Map<string, { Icon: LucideIcon; color: string }>([
  ["compare-scenarios", { Icon: GitCompareArrows, color: "text-chart-1" }],
  ["evidence-brief", { Icon: FileSearch, color: "text-chart-2" }],
  ["review-assumptions", { Icon: ClipboardCheck, color: "text-chart-3" }],
]);

function SkillIcon({ id }: { id: string }) {
  const { Icon, color } = skillIcons.get(id) ?? { Icon: ScrollText, color: "text-chart-1" };
  return <span className={`research-canvas-skill-icon ${color}`} aria-hidden="true"><Icon size={14} /></span>;
}

function slashAtCursor(input: HTMLTextAreaElement): SkillPicker | null {
  const { value, selectionStart, selectionEnd } = input;
  if (selectionStart !== selectionEnd) return null;

  const match = value.slice(0, selectionStart).match(/(?:^|\s)\/([^\s/]*)$/u);
  if (!match) return null;

  const query = match[1];
  const suffix = value.slice(selectionEnd).match(/^[^\s/]*/u)?.[0] ?? "";
  return { source: "slash", start: selectionStart - query.length - 1, end: selectionEnd + suffix.length, query };
}

export function ResearchCanvasPromptInput({
  disabled, selected, onSelect, onRemove, inputRef, prompt, onPromptChange, rows, placeholder, referenceStatus, footerAction,
}: {
  disabled: boolean;
  selected: ResearchCanvasSkill[];
  onSelect: (skill: ResearchCanvasSkill) => void;
  onRemove: (id: string) => void;
  inputRef: RefObject<HTMLTextAreaElement | null>;
  prompt: string;
  onPromptChange: (value: string) => void;
  rows: number;
  placeholder?: string;
  referenceStatus?: string;
  footerAction: ReactNode;
}) {
  const pickerId = useId();
  const [picker, setPicker] = useState<SkillPicker | null>(null);
  const [catalog, setCatalog] = useState<ResearchCanvasSkill[] | "error">();
  const [activeSkillId, setActiveSkillId] = useState<string>();
  const restoreTriggerFocus = useRef(false);
  const nextCursor = useRef<number>(null);
  const pickerDisabled = disabled || selected.length >= 3;
  const open = !!picker && !pickerDisabled;
  const query = picker?.source === "slash" ? picker.query.normalize().toLowerCase() : "";
  const results = Array.isArray(catalog) ? catalog.filter(skill =>
    [skill.id, skill.label, skill.description].some(value => value.normalize().toLowerCase().includes(query)),
  ) : [];
  const available = results.filter(skill => !selected.some(item => item.id === skill.id));
  const activeSkill = available.find(skill => skill.id === activeSkillId) ?? available[0];

  useEffect(() => {
    if (!open) {
      setPicker(null);
      setCatalog(undefined);
      setActiveSkillId(undefined);
      return;
    }
    const controller = new AbortController();
    void readResearchCanvasSkills(controller.signal).then(
      skills => { if (!controller.signal.aborted) setCatalog(skills); },
      () => { if (!controller.signal.aborted) setCatalog("error"); },
    );
    return () => controller.abort();
  }, [open]);

  useLayoutEffect(() => {
    if (nextCursor.current === null) return;
    inputRef.current?.setSelectionRange(nextCursor.current, nextCursor.current);
    nextCursor.current = null;
  }, [inputRef, prompt]);

  function updateSlashPicker(input: HTMLTextAreaElement) {
    restoreTriggerFocus.current = false;
    setPicker(pickerDisabled ? null : slashAtCursor(input));
    setActiveSkillId(undefined);
  }

  function selectSkill(skill: ResearchCanvasSkill) {
    if (picker?.source === "slash") {
      nextCursor.current = picker.start;
      onPromptChange(prompt.slice(0, picker.start) + prompt.slice(picker.end));
    }
    restoreTriggerFocus.current = false;
    setPicker(null);
    onSelect(skill);
    inputRef.current?.focus();
  }

  function handleInputKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (open && picker?.source === "slash") {
      if (event.key === "Escape") {
        event.preventDefault();
        setPicker(null);
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!activeSkill) return;
        const index = available.indexOf(activeSkill);
        const step = event.key === "ArrowDown" ? 1 : -1;
        const next = available[(index + step + available.length) % available.length];
        setActiveSkillId(next.id);
        document.getElementById(`${pickerId}-${next.id}`)?.scrollIntoView({ block: "nearest" });
        return;
      }
    }
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    if (event.repeat) return;
    if (open && picker?.source === "slash") {
      if (activeSkill) selectSkill(activeSkill);
    } else {
      const form = event.currentTarget.form;
      const submit = form?.querySelector<HTMLButtonElement>('button[type="submit"]:enabled');
      if (submit) form?.requestSubmit(submit);
    }
  }

  return <Popover open={open} onOpenChange={(next, details) => {
    if (next) {
      restoreTriggerFocus.current = true;
      setPicker({ source: "button" });
      return;
    }
    if (picker?.source === "slash" && details.reason === "outside-press" && details.event.target === inputRef.current) {
      details.cancel();
      return;
    }
    if (picker?.source === "slash" && details.reason === "escape-key") inputRef.current?.focus();
    setPicker(null);
  }}>
    <div className="research-canvas-prompt-input">
      {!!selected.length && <ul className="research-canvas-skill-tags" aria-label="선택한 스킬">
        {selected.map(skill => <li key={skill.id}>
          <SkillIcon id={skill.id} />
          <span className="research-canvas-skill-label">{skill.label}</span>
          <button type="button" disabled={disabled} aria-label={`${skill.label} 스킬 제거`} onClick={() => {
            onRemove(skill.id);
            inputRef.current?.focus();
          }}><X size={14} aria-hidden="true" /></button>
        </li>)}
      </ul>}
      <Textarea ref={inputRef} id="research-canvas-question" value={prompt} rows={rows} maxLength={4000}
        disabled={disabled} placeholder={placeholder} aria-haspopup="dialog"
        aria-controls={open ? pickerId : undefined}
        onChange={event => {
          onPromptChange(event.currentTarget.value);
          updateSlashPicker(event.currentTarget);
        }}
        onSelect={event => {
          if (open && picker?.source === "slash") {
            const next = slashAtCursor(event.currentTarget);
            if (next?.source !== "slash" || next.start !== picker.start || next.query !== picker.query || next.end !== picker.end) {
              updateSlashPicker(event.currentTarget);
            }
          }
        }}
        onKeyDown={handleInputKey} />
    </div>
    <div className="research-canvas-composer-footer">
      <PopoverTrigger disabled={pickerDisabled} render={<Button variant="ghost" size="sm" />}>
        <Sparkles aria-hidden="true" />스킬
      </PopoverTrigger>
      <span className="research-canvas-reference-count" aria-live="polite">{referenceStatus}</span>
      {footerAction}
    </div>
    <PopoverContent id={pickerId} aria-label="리서치 스킬" anchor={inputRef} side="top" align="start" sideOffset={8}
      collisionAvoidance={{ side: "none", align: "shift" }}
      className="max-h-[min(16rem,var(--available-height))] w-[var(--anchor-width)] max-w-[var(--available-width)] overflow-y-auto"
      initialFocus={picker?.source !== "slash"} finalFocus={() => restoreTriggerFocus.current}>
      {catalog === "error" ? <p role="alert">스킬 목록을 불러오지 못했습니다. 다시 열어 주세요.</p>
        : !catalog ? <p role="status">스킬을 불러오는 중…</p>
        : catalog.length === 0 ? <p role="status">사용 가능한 스킬이 없습니다.</p>
        : results.length === 0 ? <p role="status">검색 결과가 없습니다.</p>
        : <ul className="grid gap-1">
          {results.map(skill => <li key={skill.id}>
            <button id={`${pickerId}-${skill.id}`} type="button" aria-labelledby={`${pickerId}-${skill.id}-label`}
              aria-describedby={`${pickerId}-${skill.id}-description ${pickerId}-${skill.id}-command`}
              className="flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left hover:bg-accent focus-visible:bg-accent data-active:bg-accent disabled:opacity-50"
              data-active={picker?.source === "slash" && activeSkill?.id === skill.id ? "" : undefined}
              disabled={!available.includes(skill)} onClick={() => selectSkill(skill)}
              onPointerMove={() => { if (picker?.source === "slash" && available.includes(skill)) setActiveSkillId(skill.id); }}>
              <SkillIcon id={skill.id} />
              <span className="min-w-0 break-words">
                <span id={`${pickerId}-${skill.id}-label`} className="block text-sm font-medium">{skill.label}</span>
                <span id={`${pickerId}-${skill.id}-description`} className="block text-xs text-muted-foreground">{skill.description}</span>
                <span id={`${pickerId}-${skill.id}-command`} className="block text-xs text-muted-foreground">/{skill.id}</span>
              </span>
            </button>
          </li>)}
        </ul>}
    </PopoverContent>
  </Popover>;
}
