import { TestBed } from '@angular/core/testing';
import { ModelStills } from './model-stills';
import { VIEWER_ENGINE, ViewerEngine } from '../viewer/viewer-types';

describe('ModelStills', () => {
  function setup(fail: string[] = []) {
    const loads: string[] = [];
    let current = '';
    const engine = {
      load: async (url: string) => {
        loads.push(url);
        current = url;
        if (fail.includes(url)) throw new Error('bad file');
        return {};
      },
      snapshot: (size: number) => `still:${current}:${size}`,
    } as unknown as ViewerEngine;
    let made = 0;
    TestBed.configureTestingModule({ providers: [{ provide: VIEWER_ENGINE, useValue: async () => () => (made++, engine) }] });
    return { stills: TestBed.inject(ModelStills), loads, made: () => made };
  }

  it('draws each file once, in turn, with one engine', async () => {
    const { stills, loads, made } = setup();
    const [a, b, again] = await Promise.all([stills.still('/a.glb'), stills.still('/b.glb'), stills.still('/a.glb')]);
    expect([a, b, again]).toEqual(['still:/a.glb:256', 'still:/b.glb:256', 'still:/a.glb:256']);
    expect(loads).toEqual(['/a.glb', '/b.glb']);
    expect(made()).toBe(1);
  });

  it('answers null for a file that cannot be drawn and keeps going', async () => {
    const { stills } = setup(['/bad.glb']);
    expect(await stills.still('/bad.glb')).toBeNull();
    expect(await stills.still('/ok.glb')).toBe('still:/ok.glb:256');
  });
});
