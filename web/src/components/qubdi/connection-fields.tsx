import React from 'react';
import { OptionSelect } from '@/components/option-select/option-select';
import { Checkbox } from '@/platform/ui/checkbox';
import { Input } from '@/platform/ui/input';
import type { DbDialect } from '@/lib/qubdi/api';
import { DEFAULT_PORT, type ConnectionForm } from '@/lib/qubdi/connection-form';
import { PasswordInput } from './password-input';

export type ConnectionFieldValues = Pick<
    ConnectionForm,
    | 'dialect'
    | 'host'
    | 'port'
    | 'database'
    | 'user'
    | 'password'
    | 'ssl'
    | 'trustServerCertificate'
>;

export interface ConnectionFieldLabels {
    dialect: string;
    host: string;
    port: string;
    database: string;
    user: string;
    password: string;
    /** the password box's hint, which differs between new, saved and moved */
    passwordHint: string;
    ssl: string;
    trustCertificate: string;
    sslOff: string;
}

/**
 * The connection fields (dialect, host, port, database, user, password, SSL),
 * written once for the Connections dialog and the import-from-database
 * dialog. `locked` greys out everything a saved connection fixes; the
 * password stays open, as typing one replaces the saved one.
 */
export const ConnectionFields: React.FC<{
    form: ConnectionFieldValues;
    /** merges changed fields into the form */
    onChange: (patch: Partial<ConnectionFieldValues>) => void;
    labels: ConnectionFieldLabels;
    locked?: boolean;
    passwordRequired: boolean;
}> = ({ form, onChange, labels, locked = false, passwordRequired }) => (
    <>
        <div className="flex flex-wrap gap-2">
            <OptionSelect
                aria-label={labels.dialect}
                className="w-40 shrink-0"
                value={form.dialect}
                disabled={locked}
                onValueChange={(v) => {
                    const dialect = v as DbDialect;
                    // keep a port the user chose
                    onChange({
                        dialect,
                        port:
                            form.port === DEFAULT_PORT[form.dialect]
                                ? DEFAULT_PORT[dialect]
                                : form.port,
                    });
                }}
                options={[
                    { value: 'postgresql', label: 'PostgreSQL' },
                    { value: 'sqlserver', label: 'SQL Server' },
                ]}
            />
            <Input
                placeholder={labels.host}
                aria-label={labels.host}
                value={form.host}
                disabled={locked}
                onChange={(e) => onChange({ host: e.target.value })}
                required
            />
            <Input
                className="w-24"
                placeholder={labels.port}
                aria-label={labels.port}
                inputMode="numeric"
                value={form.port}
                disabled={locked}
                onChange={(e) => onChange({ port: e.target.value })}
            />
        </div>
        <Input
            placeholder={labels.database}
            aria-label={labels.database}
            value={form.database}
            disabled={locked}
            onChange={(e) => onChange({ database: e.target.value })}
            required
        />
        <Input
            placeholder={labels.user}
            aria-label={labels.user}
            autoComplete="off"
            value={form.user}
            disabled={locked}
            onChange={(e) => onChange({ user: e.target.value })}
            required
        />
        <PasswordInput
            placeholder={labels.passwordHint}
            aria-label={labels.password}
            autoComplete="new-password"
            value={form.password}
            onChange={(e) => onChange({ password: e.target.value })}
            required={passwordRequired}
        />
        <div className="flex flex-wrap gap-4 text-sm">
            <label className="flex items-center gap-2">
                <Checkbox
                    checked={form.ssl}
                    disabled={locked}
                    onCheckedChange={(v) => onChange({ ssl: v === true })}
                />
                {labels.ssl}
            </label>
            <label className="flex items-center gap-2">
                <Checkbox
                    checked={form.trustServerCertificate}
                    disabled={locked}
                    onCheckedChange={(v) =>
                        onChange({ trustServerCertificate: v === true })
                    }
                />
                {labels.trustCertificate}
            </label>
        </div>
        {!form.ssl && (
            <p role="alert" className="text-sm text-destructive">
                {labels.sslOff}
            </p>
        )}
    </>
);
