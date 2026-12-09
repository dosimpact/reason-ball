"use client";

import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/shared/ui/popover";
import { readResearchCanvasSkills, type ResearchCanvasSkill } from "../api/research-canvas";

export function ResearchCanvasSkillPicker({ disabled, selected, onSelect }: {
  disabled: boolean;
  selected: ResearchCanvasSkill[];
  onSelect: (skill: ResearchCanvasSkill) => void;
}) {
  const [open, setOpen] = useState(false);
  const picked = useRef(false);
  const [catalog, setCatalog] = useState<ResearchCanvasSkill[]>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void readResearchCanvasSkills(controller.signal).then(
      skills => { if (!controller.signal.aborted) setCatalog(skills); },
      () => { if (!controller.signal.aborted) setFailed(true); },
    );
    return () => controller.abort();
  }, [open]);

  return <Popover open={open && !disabled} onOpenChange={next => {
    if (next) {
      picked.current = false;
      setCatalog(undefined);
      setFailed(false);
    }
    setOpen(next);
  }}>
    <PopoverTrigger disabled={disabled || selected.length >= 3} render={<Button variant="outline" size="sm" />}>스킬</PopoverTrigger>
    <PopoverContent aria-label="리서치 스킬" align="start"
      finalFocus={() => !picked.current}>
      {failed ? <p role="alert">스킬 목록을 불러오지 못했습니다. 다시 열어 주세요.</p>
        : !catalog ? <p role="status">스킬을 불러오는 중…</p>
        : catalog.length === 0 ? <p>사용 가능한 스킬이 없습니다.</p>
        : <ul className="grid gap-1">
          {catalog.map(skill => <li key={skill.id}>
            <button className="w-full rounded px-2 py-1 text-left hover:bg-accent disabled:opacity-50" type="button"
              disabled={selected.some(item => item.id === skill.id)} onClick={() => {
                picked.current = true;
                setOpen(false);
                onSelect(skill);
              }}>
              <span className="block text-sm font-medium">{skill.label}</span>
              <span className="block text-xs text-muted-foreground">{skill.description}</span>
            </button>
          </li>)}
        </ul>}
    </PopoverContent>
  </Popover>;
}

export function ResearchCanvasSkillTags({ skills, disabled, onRemove }: {
  skills: ResearchCanvasSkill[];
  disabled: boolean;
  onRemove: (id: string) => void;
}) {
  if (!skills.length) return null;
  return <ul className="research-canvas-skill-tags" aria-label="선택한 스킬">
    {skills.map(skill => <li key={skill.id}>
      <span>{skill.label}</span>
      <button type="button" disabled={disabled} aria-label={`${skill.label} 스킬 제거`} onClick={() => onRemove(skill.id)}>
        <X size={14} aria-hidden="true" />
      </button>
    </li>)}
  </ul>;
}
