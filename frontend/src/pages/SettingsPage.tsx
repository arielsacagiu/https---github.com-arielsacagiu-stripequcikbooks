import React, { useEffect, useState } from "react";
import api from "../lib/api";

const SettingsPage: React.FC = () => {
  const [accounts, setAccounts] = useState<{ stripe_connected: boolean; qbo_connected: boolean } | null>(null);

  useEffect(() => {
    loadAccounts();
  }, []);

  const loadAccounts = () => {
    api.get("/integrations/accounts").then(r => setAccounts(r.data));
  };

  const disconnectStripe = async () => {
    try {
      await api.delete("/integrations/stripe");
      loadAccounts();
    } catch (e) {
      alert("Disconnect failed");
    }
  };

  const disconnectQBO = async () => {
    try {
      await api.delete("/integrations/qbo");
      loadAccounts();
    } catch (e) {
      alert("Disconnect failed");
    }
  };

  return (
    <div>
      <h1 className="text-2xl font-bold mb-4">Settings</h1>
      {accounts && (
        <div className="space-y-4">
          <div className="bg-white p-4 rounded shadow">
            <h2 className="font-medium">Stripe</h2>
            <p>Status: {accounts.stripe_connected ? "Connected" : "Not Connected"}</p>
            {accounts.stripe_connected && (
              <button onClick={disconnectStripe} className="mt-2 bg-red-600 text-white px-3 py-1 rounded">
                Disconnect
              </button>
            )}
          </div>
          <div className="bg-white p-4 rounded shadow">
            <h2 className="font-medium">QuickBooks Online</h2>
            <p>Status: {accounts.qbo_connected ? "Connected" : "Not Connected"}</p>
            {accounts.qbo_connected && (
              <button onClick={disconnectQBO} className="mt-2 bg-red-600 text-white px-3 py-1 rounded">
                Disconnect
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default SettingsPage;
