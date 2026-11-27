"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Pencil, Plus, Trash2, Users } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { ApiError } from "@/lib/api/client";
import {
  platformApi,
  type TravellerCreateRequest,
  type TravellerProfile,
} from "@/lib/api/platform";

export default function TravellersPage() {
  const [travellers, setTravellers] = useState<TravellerProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [dob, setDob] = useState("");
  const [age, setAge] = useState("");
  const [gender, setGender] = useState<string>("");
  const [relationship, setRelationship] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function refresh() {
    setLoading(true);
    setError(null);
    setAuthError(false);
    try {
      setTravellers(await platformApi.listTravellers());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setAuthError(true);
      } else {
        setError(
          err instanceof Error ? err.message : "Could not load travellers.",
        );
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    platformApi
      .listTravellers()
      .then((list) => {
        if (!cancelled) setTravellers(list);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(true);
        } else {
          setError(
            err instanceof Error ? err.message : "Could not load travellers.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function resetForm() {
    setEditingId(null);
    setFullName("");
    setDob("");
    setAge("");
    setGender("");
    setRelationship("");
  }

  function startEdit(item: TravellerProfile) {
    setEditingId(item.id);
    setFullName(item.full_name);
    setDob(item.date_of_birth ?? "");
    setAge(item.age !== null ? String(item.age) : "");
    setGender(item.gender ?? "");
    setRelationship(item.relationship_label ?? "");
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!fullName.trim()) {
      setError("Traveller name is required.");
      return;
    }
    setSaving(true);
    setError(null);
    const payload: TravellerCreateRequest = {
      full_name: fullName.trim(),
      date_of_birth: dob || null,
      age: age ? Number(age) : null,
      gender: gender ? (gender as TravellerCreateRequest["gender"]) : null,
      relationship_label: relationship.trim() || null,
    };
    try {
      if (editingId) {
        await platformApi.updateTraveller(editingId, payload);
      } else {
        await platformApi.createTraveller(payload);
      }
      resetForm();
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save traveller.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: string) {
    setError(null);
    try {
      await platformApi.deleteTraveller(id);
      setTravellers((prev) => prev.filter((item) => item.id !== id));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not remove traveller.",
      );
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-8">
        <div>
          <p className="text-primary text-xs font-semibold tracking-wider uppercase">
            Account Companions
          </p>
          <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
            <Users aria-hidden className="text-primary size-6" />
            Traveller Profiles
          </h1>
          <p className="text-muted-foreground mt-1 text-sm">
            Save frequent companions once to quickly populate adults and
            children on the Home Search page.
          </p>
        </div>

        {authError ? (
          <section className="panel-surface p-6">
            <p className="text-sm font-semibold">
              Sign in to manage saved traveller profiles.
            </p>
            <Link
              href="/login?next=/travellers"
              className="btn-ocean mt-4 inline-flex text-xs"
            >
              Sign in
            </Link>
          </section>
        ) : (
          <>
            <form
              onSubmit={handleSubmit}
              className="panel-surface space-y-4 p-6"
            >
              <h2 className="font-heading text-base font-bold">
                {editingId ? "Edit traveller" : "Add a new traveller"}
              </h2>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <div className="lg:col-span-2">
                  <label htmlFor="t-name" className="field-label">
                    Full name
                  </label>
                  <input
                    id="t-name"
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Aarav Sharma"
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="t-dob" className="field-label">
                    Date of birth
                  </label>
                  <input
                    id="t-dob"
                    type="date"
                    value={dob}
                    onChange={(e) => setDob(e.target.value)}
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="t-age" className="field-label">
                    Age (optional)
                  </label>
                  <input
                    id="t-age"
                    type="number"
                    min={0}
                    max={120}
                    value={age}
                    onChange={(e) => setAge(e.target.value)}
                    placeholder="Auto from DOB"
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="t-rel" className="field-label">
                    Relationship
                  </label>
                  <input
                    id="t-rel"
                    type="text"
                    value={relationship}
                    onChange={(e) => setRelationship(e.target.value)}
                    placeholder="Partner, Child, Friend"
                    className="field-shell h-10"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-end justify-between gap-4">
                <div className="w-full sm:w-56">
                  <label htmlFor="t-gender" className="field-label">
                    Gender (optional)
                  </label>
                  <select
                    id="t-gender"
                    value={gender}
                    onChange={(e) => setGender(e.target.value)}
                    className="field-shell h-10"
                  >
                    <option value="">Prefer not to specify</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="non_binary">Non-binary</option>
                    <option value="prefer_not_to_say">Prefer not to say</option>
                  </select>
                </div>

                <div className="flex gap-2">
                  {editingId ? (
                    <button
                      type="button"
                      onClick={resetForm}
                      className="border-border rounded-xl border px-4 py-2 text-xs font-semibold"
                    >
                      Cancel edit
                    </button>
                  ) : null}
                  <button
                    type="submit"
                    disabled={saving}
                    className="btn-ocean text-xs"
                  >
                    <Plus aria-hidden className="size-4" />
                    {editingId ? "Update traveller" : "Save traveller"}
                  </button>
                </div>
              </div>
            </form>

            {error ? (
              <p
                role="alert"
                className="text-destructive text-xs font-semibold"
              >
                {error}
              </p>
            ) : null}

            {loading ? (
              <p className="text-muted-foreground text-sm">
                Loading travellers...
              </p>
            ) : travellers.length === 0 ? (
              <section className="panel-surface text-muted-foreground p-6 text-sm">
                No saved travellers yet. Add companions above so you can select
                them quickly during trip search.
              </section>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                {travellers.map((t) => (
                  <article
                    key={t.id}
                    className="panel-surface flex items-center justify-between gap-3 p-4"
                  >
                    <div>
                      <h3 className="font-heading font-bold">{t.full_name}</h3>
                      <p className="text-muted-foreground mt-0.5 text-xs">
                        {t.relationship_label ?? "Traveller"}
                        {t.age !== null ? ` · Age ${t.age}` : ""}
                        {t.date_of_birth ? ` · DOB ${t.date_of_birth}` : ""}
                      </p>
                    </div>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => startEdit(t)}
                        aria-label={`Edit ${t.full_name}`}
                        className="border-border hover:bg-secondary rounded-lg border p-2 transition"
                      >
                        <Pencil aria-hidden className="size-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDelete(t.id)}
                        aria-label={`Delete ${t.full_name}`}
                        className="border-border hover:bg-coral/20 text-destructive rounded-lg border p-2 transition"
                      >
                        <Trash2 aria-hidden className="size-3.5" />
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </SiteShell>
  );
}
