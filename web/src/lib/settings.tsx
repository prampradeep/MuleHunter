import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

interface Settings {
  reveal: boolean;
  setReveal: (v: boolean) => void;
  analyst: string;
  setAnalyst: (v: string) => void;
  dark: boolean;
  setDark: (v: boolean) => void;
}

const Ctx = createContext<Settings | null>(null);

function load<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v === null ? fallback : (JSON.parse(v) as T);
  } catch {
    return fallback;
  }
}

function save(key: string, v: unknown) {
  try {
    localStorage.setItem(key, typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v));
  } catch {
    /* storage unavailable */
  }
}

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [reveal, setReveal] = useState<boolean>(() => load("mh.reveal", false));
  const [analyst, setAnalyst] = useState<string>(() => load("mh.analyst", "fru.analyst"));
  const [dark, setDark] = useState<boolean>(() => document.documentElement.classList.contains("dark"));

  useEffect(() => {
    save("mh.reveal", reveal);
  }, [reveal]);
  useEffect(() => {
    save("mh.analyst", analyst);
  }, [analyst]);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try {
      localStorage.setItem("mh.theme", dark ? "dark" : "light");
    } catch {
      /* storage unavailable */
    }
  }, [dark]);

  return (
    <Ctx.Provider value={{ reveal, setReveal, analyst, setAnalyst, dark, setDark }}>{children}</Ctx.Provider>
  );
}

export function useSettings(): Settings {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSettings outside provider");
  return s;
}
