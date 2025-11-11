import React, { useState } from "react";
import api from "../lib/api";
import { useNavigate, Link } from "react-router-dom";

const Signup: React.FC = () => {
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPass] = useState("");
  const [err, setErr] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const res = await api.post("/auth/signup", { email, password });
      localStorage.setItem("token", res.data.access_token);
      nav("/dashboard");
    } catch (e: any) {
      setErr(e?.response?.data?.detail || "Signup failed");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <form onSubmit={submit} className="bg-white p-6 rounded shadow w-80 flex flex-col gap-3">
        <h1 className="text-xl font-bold text-center">Sign Up</h1>
        {err && <div className="text-red-600 text-sm">{err}</div>}
        <input
          type="email"
          placeholder="Email"
          className="border rounded px-3 py-2"
          value={email}
          onChange={e => setEmail(e.target.value)}
          required
        />
        <input
          type="password"
          placeholder="Password"
          className="border rounded px-3 py-2"
          value={password}
          onChange={e => setPass(e.target.value)}
          required
        />
        <button className="bg-blue-600 text-white py-2 rounded">Sign up</button>
        <div className="text-xs text-center">
          Have an account? <Link to="/login" className="text-blue-600">Log in</Link>
        </div>
      </form>
    </div>
  );
};

export default Signup;
