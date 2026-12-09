import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ModelStills } from './model-stills';
import { Thumb, initialsOf } from './thumb';

@Component({ imports: [Thumb], template: '<app-thumb [src]="src()" [type]="type()" name="Nora Finch" />' })
class Host {
  src = signal<string | null>('/a.png');
  type = signal<'image' | 'model' | null>('image');
}

describe('Thumb', () => {
  const stills = { still: vi.fn(async (url: string) => (url === '/gone.glb' ? null : 'data:image/png;base64,QQ==')) };

  function mount() {
    TestBed.configureTestingModule({ providers: [{ provide: ModelStills, useValue: stills }] });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    return fixture;
  }
  const flush = async (f: ReturnType<typeof mount>) => {
    await f.whenStable();
    f.detectChanges();
  };
  const text = (f: ReturnType<typeof mount>) => (f.nativeElement as HTMLElement).querySelector('.initials')?.textContent ?? null;
  const img = (f: ReturnType<typeof mount>) => (f.nativeElement as HTMLElement).querySelector('img')?.getAttribute('src') ?? null;

  it('makes initials from a name', () => {
    expect(initialsOf('Nora Finch')).toBe('NF');
    expect(initialsOf(' ')).toBe('?');
  });

  it('shows the image when there is one, and initials when there is none', () => {
    const f = mount();
    expect(img(f)).toBe('/a.png');
    f.componentInstance.src.set(null);
    f.detectChanges();
    expect(img(f)).toBeNull();
    expect(text(f)).toBe('NF');
  });

  it('draws a still of a 3D file, and falls back to initials when it cannot', async () => {
    const f = mount();
    f.componentInstance.type.set('model');
    f.componentInstance.src.set('/crate.glb');
    await flush(f);
    expect(img(f)).toBe('data:image/png;base64,QQ==');
    f.componentInstance.src.set('/gone.glb');
    await flush(f);
    expect(text(f)).toBe('NF');
  });
});
