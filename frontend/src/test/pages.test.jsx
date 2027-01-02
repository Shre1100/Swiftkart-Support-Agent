import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api.js";
import Chat from "../pages/Chat.jsx";
import Escalations from "../pages/Escalations.jsx";
import Tickets from "../pages/Tickets.jsx";

vi.mock("../api.js", () => ({
  api: { chat: vi.fn(), trace: vi.fn(), conversation: vi.fn(), tickets: vi.fn(), report: vi.fn(), upload: vi.fn(),
         classify: vi.fn(), escalations: vi.fn(), resolve: vi.fn() },
}));

beforeEach(() => vi.clearAllMocks());

describe("Chat page", () => {
  const reply = { conversation_id: 1, reply: "Prepaid refunds take 5-7 business days.", status: "answered",
                  citations: ["5"], flags: [] };

  it("sends a message, shows the reply with its citation, and fills the trace panel", async () => {
    api.chat.mockResolvedValue(reply);
    api.trace.mockResolvedValue({ steps: [{ step: 1, kind: "llm", payload: { tool_calls: ["search_policy"] } }] });
    render(<Chat />);
    await userEvent.type(screen.getByLabelText("Your message"), "How long do refunds take?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText(reply.reply)).toBeInTheDocument();
    expect(screen.getByText("Answered")).toBeInTheDocument();
    expect(screen.getByTitle("Policy section 5")).toBeInTheDocument();
    expect(await screen.findByText("asked for: search_policy")).toBeInTheDocument();
    expect(api.chat).toHaveBeenCalledWith("How long do refunds take?", null);

    await userEvent.type(screen.getByLabelText("Your message"), "and for COD?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(api.chat).toHaveBeenLastCalledWith("and for COD?", 1));   // same conversation
  });

  it("explains a rate-limited backend in plain words", async () => {
    api.chat.mockRejectedValue(Object.assign(new Error("Sorry"), { status: 503 }));
    render(<Chat />);
    await userEvent.type(screen.getByLabelText("Your message"), "hi");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/rate limited/);
  });

  it("shows which rule escalated the case", async () => {
    api.chat.mockResolvedValue({ conversation_id: 2, reply: "I'm passing this to a human agent.", status: "escalated",
                                 citations: [], flags: ["rule:legal_threat", "rule_escalation"] });
    api.trace.mockResolvedValue({ steps: [] });
    render(<Chat />);
    await userEvent.click(screen.getByRole("button", { name: /I never ordered this/ }));   // example chip sends it
    expect(await screen.findByText("rule: legal threat")).toBeInTheDocument();
    expect(screen.getByText("Passed to a human")).toBeInTheDocument();
  });

  it("does not send empty messages", async () => {
    render(<Chat />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });
});

describe("Escalations page", () => {
  const item = { id: 7, conversation_id: 3, reason: "refund_over_limit, repeat_contact", priority: "medium",
                 status: "open", summary: "Refund asked on SK-100002 above the limit." };

  it("lists open cases, shows the conversation and trace, and resolves", async () => {
    api.escalations.mockResolvedValue({ items: [item] });
    api.conversation.mockResolvedValue({ messages: [{ role: "user", content: "refund status of SK-100002" }] });
    api.trace.mockResolvedValue({ steps: [{ step: 1, kind: "final", payload: { status: "escalated" } }] });
    api.resolve.mockResolvedValue({ id: 7, status: "resolved" });
    render(<Escalations />);

    expect(await screen.findByText("#7")).toBeInTheDocument();
    expect(screen.getByText("refund over limit")).toBeInTheDocument();
    expect(screen.getByText("repeat contact")).toBeInTheDocument();
    expect(api.escalations).toHaveBeenCalledWith("open");

    await userEvent.click(screen.getByRole("button", { name: /View conversation and trace/ }));
    expect(await screen.findByText(/refund status of SK-100002/)).toBeInTheDocument();
    expect(screen.getByText("escalated")).toBeInTheDocument();

    api.escalations.mockResolvedValue({ items: [] });
    await userEvent.click(screen.getByRole("button", { name: "Resolve" }));
    await waitFor(() => expect(api.resolve).toHaveBeenCalledWith(7));
    expect(await screen.findByText(/Nothing here/)).toBeInTheDocument();
  });

  it("switches tabs", async () => {
    api.escalations.mockResolvedValue({ items: [] });
    render(<Escalations />);
    await screen.findByText(/Nothing here/);
    await userEvent.click(screen.getByRole("button", { name: "Resolved" }));
    await waitFor(() => expect(api.escalations).toHaveBeenLastCalledWith("resolved"));
  });
});

describe("Tickets page", () => {
  const ticket = { ticket_id: "TK-0001", received_at: "2026-11-20T10:00:00", customer_name: "Aarav", channel: "email",
                   raw_message: "WHERE is sk 100001???\n\nRegards,\nAarav", clean_text: "WHERE is SK-100001?",
                   order_id: "SK-100001", language: "english", flags: ["id_reformatted", "signature_removed"],
                   duplicate_of: null, category: "delivery_delay" };
  const report = { total_tickets: 1, unique_tickets: 1, duplicates: 0, noise: {}, language: {},
                   order_id_on_real_messages: {}, other_fixes: {}, flag_counts: { hinglish: 3, id_reformatted: 1 } };

  it("shows the report and tickets, expands raw versus cleaned text, and filters", async () => {
    api.report.mockResolvedValue(report);
    api.tickets.mockResolvedValue({ total: 1, items: [ticket] });
    render(<Tickets />);

    expect(await screen.findByText("TK-0001")).toBeInTheDocument();
    expect(screen.getByText("Showing 1 of 1")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("id reformatted")).toBeInTheDocument();

    await userEvent.click(screen.getByText("TK-0001"));
    expect(screen.getByText(/RAW \(as received, email\)/)).toBeInTheDocument();
    expect(screen.getByText(/Regards,/)).toBeInTheDocument();             // the raw text still has the signature

    await userEvent.selectOptions(screen.getByLabelText("Category"), "lost_parcel");
    await waitFor(() => expect(api.tickets).toHaveBeenLastCalledWith(expect.objectContaining({ category: "lost_parcel" })));
    await userEvent.click(screen.getByLabelText("Include duplicates"));
    await waitFor(() => expect(api.tickets).toHaveBeenLastCalledWith(expect.objectContaining({ include_duplicates: false })));
  });

  it("shows an empty-state message and backend errors", async () => {
    api.report.mockRejectedValue(new Error("Cannot reach the server. Is the backend running?"));
    api.tickets.mockResolvedValue({ total: 0, items: [] });
    render(<Tickets />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Cannot reach the server/);
  });
});
