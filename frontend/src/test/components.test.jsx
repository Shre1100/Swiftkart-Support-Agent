import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import CleaningReport from "../components/CleaningReport.jsx";
import TraceViewer from "../components/TraceViewer.jsx";
import { CitationChip, StatusBadge } from "../components/ui.jsx";

describe("small components", () => {
  it("shows a readable status label and falls back for unknown ones", () => {
    const { rerender } = render(<StatusBadge status="escalated" />);
    expect(screen.getByText("Passed to a human")).toBeInTheDocument();
    rerender(<StatusBadge status="weird" />);
    expect(screen.getByText("weird")).toBeInTheDocument();
  });

  it("shows a citation chip for a policy section", () => {
    render(<CitationChip label="5" />);
    expect(screen.getByTitle("Policy section 5")).toHaveTextContent("§ 5");
  });
});

describe("TraceViewer", () => {
  it("explains the empty state", () => {
    render(<TraceViewer steps={[]} />);
    expect(screen.getByText(/No agent steps yet/)).toBeInTheDocument();
  });

  it("describes each step in plain words", () => {
    const steps = [
      { step: 1, kind: "llm", payload: { tool_calls: ["search_policy"] } },
      { step: 2, kind: "tool_call", payload: { name: "get_order_status", by: "rule" } },
      { step: 3, kind: "tool_result", payload: { name: "get_order_status", ok: false } },
      { step: 4, kind: "llm", payload: { tool_calls: [] } },
      { step: 5, kind: "final", payload: { status: "escalated", rules: ["legal_threat"] } },
    ];
    render(<TraceViewer steps={steps} />);
    expect(screen.getByText("asked for: search_policy")).toBeInTheDocument();
    expect(screen.getByText(/run by a code rule/)).toBeInTheDocument();
    expect(screen.getByText("get_order_status: rejected or failed")).toBeInTheDocument();
    expect(screen.getByText("finished gathering (no more tool calls)")).toBeInTheDocument();
    expect(screen.getByText("escalated: legal_threat")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
  });
});

describe("CleaningReport", () => {
  it("renders the headline numbers", () => {
    render(<CleaningReport report={{
      total_tickets: 304, unique_tickets: 277, duplicates: 27,
      noise: { spam: 5, empty: 5, acknowledgement: 8 },
      order_id_on_real_messages: { valid_found: 200, reformatted_to_standard: 134, malformed_unrecoverable: 15, none_found: 79 },
      language: { english: 235, hinglish: 69 }, other_fixes: { signatures_removed: 119, all_caps_messages: 21 },
    }} />);
    expect(screen.getByText("304")).toBeInTheDocument();
    expect(screen.getByText("27 duplicates removed")).toBeInTheDocument();
    expect(screen.getByText("18")).toBeInTheDocument();        // 5 + 5 + 8 noise messages
    expect(screen.getByText("69")).toBeInTheDocument();
  });

  it("renders nothing without a report", () => {
    const { container } = render(<CleaningReport report={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
