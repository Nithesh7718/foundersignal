"use client";

import React, { useMemo, useState } from "react";
import {
  Check,
  Copy,
  FileText,
  ListTree,
  Play,
  Quote,
  Sparkles,
  User,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Transcript } from "@/lib/api";

interface TranscriptViewProps {
  transcript: Transcript;
  highlightedQuote?: string | null;
  activeTimeSeconds?: number | null;
  onSeekToTime?: (seconds: number) => void;
}

function formatTimestamp(secs: number): string {
  if (isNaN(secs) || secs < 0) return "0:00";
  const mins = Math.floor(secs / 60);
  const rem = Math.floor(secs % 60);
  return `${mins}:${rem < 10 ? "0" : ""}${rem}`;
}

function renderHighlightedText(text: string, quote?: string | null): React.ReactNode {
  if (!quote || !quote.trim()) return text;
  const idx = text.indexOf(quote);
  if (idx === -1) return text;
  const before = text.slice(0, idx);
  const match = text.slice(idx, idx + quote.length);
  const after = text.slice(idx + quote.length);
  return (
    <>
      {before}
      <mark className="bg-amber-200/80 dark:bg-amber-500/30 text-foreground px-1 py-0.5 rounded font-medium">
        {match}
      </mark>
      {after}
    </>
  );
}

export function TranscriptView({
  transcript,
  highlightedQuote,
  activeTimeSeconds,
  onSeekToTime,
}: TranscriptViewProps) {
  const [copied, setCopied] = useState(false);
  const segments = useMemo(
    () => transcript.metadata_payload?.segments ?? [],
    [transcript.metadata_payload]
  );
  const [viewMode, setViewMode] = useState<"segments" | "raw">(
    segments.length > 0 ? "segments" : "raw"
  );

  const handleCopy = async () => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(transcript.raw_transcript);
      } else {
        throw new Error("Clipboard API not available");
      }
    } catch {
      try {
        const textarea = document.createElement("textarea");
        textarea.value = transcript.raw_transcript;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand("copy");
        document.body.removeChild(textarea);
      } catch {
        // Ignore fallback error
      }
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };


  const confidencePct =
    transcript.confidence !== undefined && transcript.confidence !== null
      ? Math.round(transcript.confidence * 100)
      : null;

  return (
    <Card className="border border-border/80 shadow-sm" data-testid="transcript-card">
      <CardHeader className="pb-3 border-b bg-muted/20">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
              <FileText className="h-4 w-4" />
            </div>
            <div>
              <CardTitle className="text-base font-semibold leading-tight">
                Transcript
              </CardTitle>
              <div className="flex items-center gap-2 mt-1">
                <span className="text-xs text-muted-foreground">
                  Engine: <span className="font-medium text-foreground">{transcript.provider.replace("_", " ")}</span>
                </span>
                {transcript.language_code && (
                  <span className="text-xs text-muted-foreground uppercase font-mono">
                    &bull; {transcript.language_code}
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {segments.length > 0 && (
              <div className="flex items-center bg-background border rounded-lg p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setViewMode("segments")}
                  className={`px-2 py-1 rounded-md flex items-center gap-1 transition-colors ${
                    viewMode === "segments"
                      ? "bg-primary/10 text-primary font-semibold"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <ListTree className="h-3 w-3" />
                  Timeline
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("raw")}
                  className={`px-2 py-1 rounded-md transition-colors ${
                    viewMode === "raw"
                      ? "bg-primary/10 text-primary font-semibold"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Full Text
                </button>
              </div>
            )}

            {confidencePct !== null && (
              <Badge
                variant={confidencePct >= 80 ? "success" : "warning"}
                className="gap-1 font-mono text-xs"
                data-testid="transcript-confidence-badge"
              >
                <Sparkles className="h-3 w-3" />
                {confidencePct}% Transcription Confidence
              </Badge>
            )}

            <Button
              variant="outline"
              size="sm"
              onClick={handleCopy}
              className="gap-1.5 text-xs h-8"
              data-testid="copy-transcript-btn"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy
                </>
              )}
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent className="p-6">
        {transcript.raw_transcript.trim() ? (
          viewMode === "segments" && segments.length > 0 ? (
            <div className="space-y-2.5" data-testid="transcript-text">
              {segments.map((seg, idx) => {
                const isActive =
                  activeTimeSeconds !== undefined &&
                  activeTimeSeconds !== null &&
                  activeTimeSeconds >= seg.start_time &&
                  activeTimeSeconds <= seg.end_time;
                const hasQuote =
                  Boolean(highlightedQuote?.trim()) &&
                  seg.text.toLowerCase().includes(highlightedQuote!.trim().toLowerCase());

                return (
                  <div
                    key={`${seg.start_time}-${idx}`}
                    className={`rounded-lg border p-3 transition-colors ${
                      hasQuote
                        ? "border-amber-500/60 bg-amber-500/10"
                        : isActive
                        ? "border-primary/60 bg-primary/5"
                        : "border-border/60 bg-muted/20 hover:bg-muted/40"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
                        <User className="h-3 w-3 text-primary" />
                        {seg.speaker || `Speaker ${idx + 1}`}
                      </span>
                      <button
                        type="button"
                        onClick={() => onSeekToTime?.(seg.start_time)}
                        disabled={!onSeekToTime}
                        className="inline-flex items-center gap-1 text-[11px] font-mono text-primary hover:underline disabled:opacity-60"
                        title="Play audio at this timestamp"
                      >
                        <Play className="h-2.5 w-2.5 fill-current" />
                        {formatTimestamp(seg.start_time)} – {formatTimestamp(seg.end_time)}
                      </button>
                    </div>
                    <p className="text-sm leading-relaxed text-foreground">
                      {renderHighlightedText(seg.text, highlightedQuote)}
                    </p>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="relative">
              <Quote className="h-8 w-8 text-muted-foreground/15 absolute -top-2 -left-2 -z-0 pointer-events-none" />
              <div
                className="relative z-10 text-sm leading-relaxed text-foreground whitespace-pre-wrap font-normal"
                data-testid="transcript-text"
              >
                {renderHighlightedText(transcript.raw_transcript, highlightedQuote)}
              </div>
            </div>
          )
        ) : (
          <p className="text-sm text-muted-foreground italic" data-testid="transcript-empty-text">
            (No speech detected in this audio recording)
          </p>
        )}
      </CardContent>
    </Card>
  );
}
