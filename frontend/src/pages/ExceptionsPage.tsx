import React, { useEffect, useState } from "react";
import api from "../lib/api";

interface Exception {
  id: number;
  stripe_object_id: string;
  qbo_ref: string;
  type: string;
  message: string;
  created_at: string;
}

const ExceptionsPage: React.FC = () => {
  const [exceptions, setExceptions] = useState<Exception[]>([]);

  useEffect(() => {
    loadExceptions();
  }, []);

  const loadExceptions = () => {
    api.get("/exceptions").then(r => setExceptions(r.data));
  };

  const resolve = async (id: number) => {
    try {
      await api.post(`/exceptions/${id}/resolve`);
      loadExceptions();
    } catch (e) {
      alert("Resolve failed");
    }
  };

  return (
    <div>
      <h1 className="text-2xl font-bold mb-4">Exceptions</h1>
      <div className="space-y-2">
        {exceptions.map(ex => (
          <div key={ex.id} className="bg-white p-4 rounded shadow">
            <div className="flex justify-between">
              <div>
                <div className="font-medium">{ex.type}</div>
                <div className="text-sm text-gray-600">{ex.message}</div>
                <div className="text-xs text-gray-500">{ex.created_at}</div>
              </div>
              <button
                onClick={() => resolve(ex.id)}
                className="bg-green-600 text-white px-3 py-1 rounded"
              >
                Resolve
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export default ExceptionsPage;
