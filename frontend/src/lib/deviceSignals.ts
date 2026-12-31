"use client";

export interface BrowserDeviceSignals {
  user_agent: string;
  client_hints?: {
    platform?: string;
    platformVersion?: string;
    mobile?: boolean;
    model?: string;
  };
}

export async function collectBrowserDeviceSignals(): Promise<BrowserDeviceSignals> {
  if (typeof navigator === "undefined") {
    return { user_agent: "" };
  }
  const signals: BrowserDeviceSignals = {
    user_agent: navigator.userAgent || "",
  };
  const uaData = (navigator as unknown as {
    userAgentData?: {
      platform?: string;
      mobile?: boolean;
      getHighEntropyValues?: (hints: string[]) => Promise<{
        platform?: string;
        platformVersion?: string;
        mobile?: boolean;
        model?: string;
      }>;
    };
  }).userAgentData;

  if (uaData) {
    try {
      if (uaData.getHighEntropyValues) {
        const he = await uaData.getHighEntropyValues([
          "platform",
          "platformVersion",
          "mobile",
          "model",
        ]);
        signals.client_hints = {
          platform: he.platform || uaData.platform,
          platformVersion: he.platformVersion,
          mobile: typeof he.mobile === "boolean" ? he.mobile : uaData.mobile,
          model: he.model,
        };
      } else {
        signals.client_hints = {
          platform: uaData.platform,
          mobile: uaData.mobile,
        };
      }
    } catch {
      signals.client_hints = {
        platform: uaData.platform,
        mobile: uaData.mobile,
      };
    }
  }
  return signals;
}
