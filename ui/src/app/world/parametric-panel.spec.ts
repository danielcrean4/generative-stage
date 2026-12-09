import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { ParametricApi } from './parametric-api';
import { ParametricPanel } from './parametric-panel';
import { ParamModel, ParametricInfo } from './parametric-model';
import { WorldApi } from './world-api';
import { Entity } from './world-models';

const MODEL = { selector: null, fields: [{ name: 'cooldown', type: 'number', min: 0, max: 5, step: 0.1, default: 1, builders: null, when: null }] } as unknown as ParamModel;
const ENTITY = { id: 'e1', kind: 'weapon', revision: 1, archived: false, title: 'Spear', data: { cooldown: 1 }, created_at: '', updated_at: '' } as Entity;

@Component({ imports: [ParametricPanel], template: '<app-parametric-panel slug="p" kind="weapon" [model]="model" [entity]="entity" />' })
class Host {
  model = MODEL;
  entity = ENTITY;
}

describe('ParametricPanel', () => {
  let previews: number;
  async function show(hasKit: boolean): Promise<ComponentFixture<Host>> {
    previews = 0;
    TestBed.configureTestingModule({
      providers: [
        { provide: ParametricApi, useValue: { info: () => of({ has_kit: hasKit } as ParametricInfo), preview: () => { previews++; return of({ id: 'x', still: 's', gates: [] }); } } },
        { provide: WorldApi, useValue: {} },
      ],
    });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  }

  it('is not shown for a kind that has a bounded number but no kit table, and asks for no picture', async () => {
    const fixture = await show(false);
    expect(fixture.nativeElement.querySelector('[data-panel="parametric"]')).toBeNull();
    expect(previews).toBe(0);
  });

  it('is shown for a kind with a kit table', async () => {
    const fixture = await show(true);
    expect(fixture.nativeElement.querySelector('[data-panel="parametric"]')).not.toBeNull();
  });
});
