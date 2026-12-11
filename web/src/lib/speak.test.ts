import { describe, expect, it, vi } from "vitest";
import { base64ToBytes, clipForSpeech, FALLBACK_LANGUAGES, fetchLanguages, speak, SpeakError, SPEAK_LIMIT } from "./speak";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("fetchLanguages", () => {
  it("reads the server's list and whether it can speak", async () => {
    const f = vi.fn(async () => json({ languages: { "en-IN": "English", "hi-IN": "Hindi" }, available: true }));
    await expect(fetchLanguages(f as unknown as typeof fetch, "/api")).resolves.toEqual({
      languages: { "en-IN": "English", "hi-IN": "Hindi" }, available: true,
    });
    expect(f).toHaveBeenCalledWith("/api/speak/languages");
  });
  it("says when the server has no key", async () => {
    const f = async () => json({ languages: { "en-IN": "English" }, available: false });
    expect((await fetchLanguages(f as unknown as typeof fetch)).available).toBe(false);
  });
  it("falls back to the built-in list when the server is down", async () => {
    const f = async () => { throw new TypeError("Failed to fetch"); };
    const r = await fetchLanguages(f as unknown as typeof fetch);
    expect(r).toEqual({ languages: FALLBACK_LANGUAGES, available: null });
    expect(Object.keys(r.languages)).toEqual(["en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN"]);
  });
  it("treats a server without the speech routes as not available", async () => {
    const f = async () => json({ error: "not found" }, 404);
    expect(await fetchLanguages(f as unknown as typeof fetch)).toEqual({ languages: FALLBACK_LANGUAGES, available: false });
  });
  it("ignores a body that is not the expected shape", async () => {
    const f = async () => new Response("<html>", { status: 200 });
    expect(await fetchLanguages(f as unknown as typeof fetch)).toEqual({ languages: FALLBACK_LANGUAGES, available: null });
  });
});

describe("speak", () => {
  it("posts the text and language and returns the audio", async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => json({ language: "hi-IN", text: "नमस्ते", mime: "audio/wav", audio: "UklGRg==" }));
    const r = await speak("Hello", "hi-IN", { fetchImpl: f as unknown as typeof fetch, base: "/api" });
    expect(r).toEqual({ language: "hi-IN", text: "नमस्ते", mime: "audio/wav", audio: "UklGRg==" });
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/speak");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ text: "Hello", language: "hi-IN" });
  });
  it("turns the server's error into a SpeakError with its code and message", async () => {
    const f = async () => json({ error: { code: "unavailable", message: "No speech key on this server." } }, 503);
    const err = await speak("Hello", "en-IN", { fetchImpl: f as unknown as typeof fetch }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(SpeakError);
    expect(err).toMatchObject({ code: "unavailable", status: 503, message: "No speech key on this server." });
  });
  it("uses a plain message when the server sends none", async () => {
    const f = async () => json({ error: { code: "bad_language" } }, 400);
    await expect(speak("Hello", "xx-IN", { fetchImpl: f as unknown as typeof fetch })).rejects.toMatchObject({
      code: "bad_language", message: "This language is not supported.",
    });
  });
  it("reads a 404 as a server that cannot speak", async () => {
    const f = async () => new Response("Not found", { status: 404 });
    await expect(speak("Hello", "en-IN", { fetchImpl: f as unknown as typeof fetch })).rejects.toMatchObject({ code: "unavailable" });
  });
  it("never throws anything but a SpeakError when the network fails", async () => {
    const f = async () => { throw new TypeError("Failed to fetch"); };
    await expect(speak("Hello", "en-IN", { fetchImpl: f as unknown as typeof fetch })).rejects.toMatchObject({ code: "unreachable" });
  });
  it("gives up after the timeout", async () => {
    const f = (_url: string, init?: RequestInit) => new Promise<Response>((_, reject) => {
      init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    });
    await expect(speak("Hello", "en-IN", { fetchImpl: f as unknown as typeof fetch, timeoutMs: 5 })).rejects.toMatchObject({ code: "timeout" });
  });
  it("rejects an answer without audio", async () => {
    const f = async () => json({ language: "en-IN", text: "Hello" });
    await expect(speak("Hello", "en-IN", { fetchImpl: f as unknown as typeof fetch })).rejects.toMatchObject({ code: "bad_response" });
  });
  it("does not call the server for empty text", async () => {
    const f = vi.fn();
    await expect(speak("   ", "en-IN", { fetchImpl: f as unknown as typeof fetch })).rejects.toBeInstanceOf(SpeakError);
    expect(f).not.toHaveBeenCalled();
  });
  it("clips long text to the limit before sending it", async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => json({ audio: "AA==" }));
    await speak("A short sentence. ".repeat(400), "en-IN", { fetchImpl: f as unknown as typeof fetch });
    const sent = JSON.parse(String(f.mock.calls[0][1]?.body)).text as string;
    expect(sent.length).toBeLessThanOrEqual(SPEAK_LIMIT);
    expect(sent.endsWith(".")).toBe(true);
  });
});

describe("clipForSpeech", () => {
  it("keeps short text and squeezes white space", () => {
    expect(clipForSpeech("  One.\n\nTwo.  ")).toBe("One. Two.");
  });
  it("cuts at the last full sentence that fits", () => {
    expect(clipForSpeech("First sentence here. Second sentence is longer.", 30)).toBe("First sentence here.");
  });
  it("cuts at a word when no sentence ends in range", () => {
    expect(clipForSpeech("alpha beta gamma delta epsilon", 20)).toBe("alpha beta gamma");
  });
});

describe("base64ToBytes", () => {
  it("decodes base64", () => {
    expect([...base64ToBytes("UklGRg==")]).toEqual([82, 73, 70, 70]);
  });
});
