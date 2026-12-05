import React from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { AdminUser, ProjectMember } from '@/lib/qubdi/api';
import { ProjectMembers } from './project-members';

// the picker searches the server; here it just offers one person to choose
vi.mock('@/components/qubdi/user-picker', () => ({
    UserPicker: ({
        selected,
        onSelect,
        excludeIds,
    }: {
        selected: AdminUser | null;
        onSelect: (u: AdminUser | null) => void;
        excludeIds: ReadonlySet<string>;
    }) => (
        <div>
            <span data-testid="excluded">{[...excludeIds].join(',')}</span>
            <span data-testid="picked">{selected?.email ?? 'none'}</span>
            <button
                type="button"
                onClick={() =>
                    onSelect({ id: 'u9', email: 'new@x.test' } as AdminUser)
                }
            >
                pick
            </button>
        </div>
    ),
}));

const member = (email: string, role: ProjectMember['role']): ProjectMember => ({
    userId: `id-${email}`,
    email,
    role,
});

const setup = (members: ProjectMember[], busy = false) => {
    const onAssign = vi.fn().mockResolvedValue(true);
    const onChangeRole = vi.fn();
    const onRemove = vi.fn();
    render(
        <ProjectMembers
            members={members}
            busy={busy}
            onAssign={onAssign}
            onChangeRole={onChangeRole}
            onRemove={onRemove}
        />
    );
    return { onAssign, onChangeRole, onRemove };
};

describe('ProjectMembers', () => {
    it('says so when nobody is assigned', () => {
        setup([]);
        const list = screen.getByRole('list', { name: 'Assigned users' });
        expect(within(list).getByText(/Nobody is assigned yet/)).toBeVisible();
    });

    it('lists each member with a remove button, and tells the picker who to leave out', () => {
        const { onRemove } = setup([
            member('a@x.test', 'editor'),
            member('b@x.test', 'viewer'),
        ]);
        const list = screen.getByRole('list', { name: 'Assigned users' });
        expect(within(list).getAllByRole('listitem')).toHaveLength(2);
        expect(screen.getByTestId('excluded')).toHaveTextContent(
            'id-a@x.test,id-b@x.test'
        );
        fireEvent.click(
            screen.getByRole('button', { name: 'Remove b@x.test' })
        );
        expect(onRemove).toHaveBeenCalledWith(member('b@x.test', 'viewer'));
    });

    it('assigns the chosen person with the chosen role, then clears the choice', async () => {
        const { onAssign } = setup([]);
        const assign = screen.getByRole('button', { name: 'Assign' });
        expect(assign).toBeDisabled();
        fireEvent.click(screen.getByText('pick'));
        expect(screen.getByTestId('picked')).toHaveTextContent('new@x.test');
        expect(assign).toBeEnabled();
        fireEvent.click(assign);
        expect(onAssign).toHaveBeenCalledWith(
            expect.objectContaining({ email: 'new@x.test' }),
            'viewer'
        );
        expect(await screen.findByText('none')).toBeInTheDocument();
    });

    it('keeps the choice when the server refuses the assignment', async () => {
        const onAssign = vi.fn().mockResolvedValue(false);
        render(
            <ProjectMembers
                members={[]}
                busy={false}
                onAssign={onAssign}
                onChangeRole={vi.fn()}
                onRemove={vi.fn()}
            />
        );
        fireEvent.click(screen.getByText('pick'));
        fireEvent.click(screen.getByRole('button', { name: 'Assign' }));
        await vi.waitFor(() => expect(onAssign).toHaveBeenCalled());
        expect(screen.getByTestId('picked')).toHaveTextContent('new@x.test');
    });

    it('disables every change while busy', () => {
        setup([member('a@x.test', 'editor')], true);
        expect(
            screen.getByRole('button', { name: 'Remove a@x.test' })
        ).toBeDisabled();
        expect(screen.getByRole('button', { name: 'Assign' })).toBeDisabled();
    });
});
