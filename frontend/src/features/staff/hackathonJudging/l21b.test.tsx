import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { previewQuery } from './l21bApi';
import { JudgePicker } from './judges';
import { RoundSettingsFields } from './RoundSettingsFields';
import { ScoreNextBar } from './ScoreNextBar';
import type { Assignment } from './types';

describe('L21b judging helpers', () => {
  it('builds the finalist preview query for top N and hand-picked selections', () => {
    expect(previewQuery({ source_round_id: 1, target_round_id: 2, selection: 'top_n', top_n: 5 }))
      .toBe('source_round_id=1&target_round_id=2&selection=top_n&top_n=5');
    expect(previewQuery({ source_round_id: 1, target_round_id: 2, selection: 'manual', snapshot_ids: [7, 9] }))
      .toBe('source_round_id=1&target_round_id=2&selection=manual&snapshot_ids=7%2C9');
  });
  it('keeps only positive whole panel IDs', () => {
    const change = vi.fn();
    const judges = [3, 4, 9].map(id => ({ judge_role_assignment_id: id, name: `Judge name ${id}`, active: true, track_ids: [] }));
    const { rerender } = render(<JudgePicker legend="Panel" judges={judges} value={[3]} onChange={change} />);
    expect(screen.queryByRole('textbox')).toBeNull();
    fireEvent.click(screen.getByLabelText('Judge name 9'));
    expect(change).toHaveBeenLastCalledWith([3, 9]);
    fireEvent.click(screen.getByRole('button', { name: 'Choose every judge' }));
    expect(change).toHaveBeenLastCalledWith([3, 4, 9]);
    rerender(<JudgePicker legend="Panel" judges={judges} value={[9]} onChange={change} />);
    fireEvent.click(screen.getByLabelText('Judge name 9'));
    expect(change).toHaveBeenLastCalledWith([]);
  });
  it('labels every round setting for assistive technology', () => {
    const change = vi.fn();
    render(<RoundSettingsFields value={{ visibility: 'assigned', fresh_eyes: false, panel: [] }} onChange={change} judges={[{ judge_role_assignment_id: 7, name: 'Asha Rao', active: true, track_ids: [] }]} />);
    expect(screen.getByLabelText('What judges see')).toBeTruthy();
    expect(screen.getByLabelText(/Fresh eyes/)).toBeTruthy();
    expect(screen.getByRole('group', { name: /Judge panel/ })).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Asha Rao'));
    expect(change).toHaveBeenCalledWith(expect.objectContaining({ panel: [7] }));
  });
  it('offers Score next only for weighted rounds', () => {
    const client = new QueryClient();
    const row = (round_id: number, mode: string) => ({ id: round_id, round_id, mode } as unknown as Assignment);
    const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' };
    // ScoreNextBar now renders the opened project's editor itself (D12); the bar's offer is what is tested here.
    const renderEditor = () => null;
    const { rerender } = render(<QueryClientProvider client={client}><ScoreNextBar scope={scope} assignments={[row(4, 'top3')]} renderEditor={renderEditor} /></QueryClientProvider>);
    expect(screen.queryByRole('button', { name: /Score next project/ })).toBeNull();
    rerender(<QueryClientProvider client={client}><ScoreNextBar scope={scope} assignments={[row(4, 'weighted_1_5')]} renderEditor={renderEditor} /></QueryClientProvider>);
    expect(screen.getByRole('button', { name: 'Score next project' })).toBeTruthy();
  });
});
