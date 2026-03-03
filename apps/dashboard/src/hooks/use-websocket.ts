"use client";
import { useEffect, useRef, useState, useCallback } from "react";
import { getWSClient } from "@/lib/ws";

export function useWebSocket(channel: string) {
  const [messages, setMessages] = useState<unknown[]>([]);
  const clientRef = useRef(getWSClient());

  useEffect(() => {
    const client = clientRef.current;
    client.connect();

    const unsub = client.subscribe(channel, (msg) => {
      setMessages((prev) => [msg, ...prev].slice(0, 50));
    });

    return () => { unsub(); };
  }, [channel]);

  const clear = useCallback(() => setMessages([]), []);

  return { messages, clear };
}
