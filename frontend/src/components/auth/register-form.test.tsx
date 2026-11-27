import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RegisterForm } from "@/components/auth/register-form";

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("registration and email verification", () => {
  beforeEach(() => {
    replace.mockReset();
  });

  it("verifies the email, establishes a session, then routes to location onboarding", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/register")) {
        return jsonResponse({ message: "Accepted." }, 202);
      }
      if (url.endsWith("/auth/verify-email")) {
        return jsonResponse({ message: "Email address verified." });
      }
      if (url.endsWith("/auth/login")) {
        return jsonResponse({
          user: {
            id: "user-1",
            full_name: "Alex Morgan",
            email: "alex@example.com",
            created_at: "2026-01-01T00:00:00Z",
          },
          expires_at: "2026-01-01T12:00:00Z",
        });
      }
      if (url.endsWith("/users/me/profile")) {
        return jsonResponse({ default_location: null });
      }
      throw new Error(`Unexpected API request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("Your name"), "Alex Morgan");
    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.type(screen.getByLabelText("Password"), "correct-horse-battery");
    await user.type(
      screen.getByLabelText("Confirm password"),
      "correct-horse-battery",
    );
    await user.click(
      screen.getByRole("button", { name: /create your account/i }),
    );

    const code = await screen.findByLabelText("Verification code");
    await user.type(code, "123456");
    await user.click(screen.getByRole("button", { name: /verify email/i }));

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/onboarding"));
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
      "/api/v1/auth/register",
      "/api/v1/auth/verify-email",
      "/api/v1/auth/login",
      "/api/v1/users/me/profile",
    ]);
  });

  it("blocks weak or mismatched passwords before calling the API", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("Your name"), "Alex Morgan");
    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.type(screen.getByLabelText("Password"), "short");
    await user.type(screen.getByLabelText("Confirm password"), "different");
    await user.click(
      screen.getByRole("button", { name: /create your account/i }),
    );

    expect(
      await screen.findByText("Use at least 12 characters."),
    ).toBeInTheDocument();
    expect(screen.getByText("Passwords do not match.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
